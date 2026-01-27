"""
Hacker News scraper using the Algolia API.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import List, Optional
import httpx

from .base import BaseScraper, ContentItem, ContentSource
from config import HackerNewsConfig


class HackerNewsScraper(BaseScraper):
    """
    Scraper for Hacker News using Algolia's search API.

    The Algolia API provides fast, full-text search over HN content.
    Endpoint: https://hn.algolia.com/api/v1/

    API docs: https://hn.algolia.com/api
    """

    # Algolia HN API endpoints
    SEARCH_URL = "https://hn.algolia.com/api/v1/search"
    SEARCH_BY_DATE_URL = "https://hn.algolia.com/api/v1/search_by_date"
    ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{}.json"

    def __init__(self, config: HackerNewsConfig):
        super().__init__(config)
        self.min_score = config.min_score
        self.min_comments = config.min_comments
        self.max_items = config.max_items

    @property
    def source(self) -> ContentSource:
        return ContentSource.HACKER_NEWS

    async def fetch(self) -> List[ContentItem]:
        """
        Fetch top stories from Hacker News.

        Uses Algolia search API to get recent high-engagement stories.
        """
        items: List[ContentItem] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            # Get stories from the last 48 hours
            timestamp_48h_ago = int((datetime.now(timezone.utc) - timedelta(hours=48)).timestamp())

            # Search for front page stories
            params = {
                "tags": "story",
                "numericFilters": f"created_at_i>{timestamp_48h_ago},points>={self.min_score}",
                "hitsPerPage": min(self.max_items * 2, 100),  # Fetch extra for filtering
            }

            try:
                response = await client.get(self.SEARCH_BY_DATE_URL, params=params)
                response.raise_for_status()
                data = response.json()

                for hit in data.get("hits", []):
                    item = await self._parse_hit(hit, client)
                    if item and item.comment_count >= self.min_comments:
                        items.append(item)

                    if len(items) >= self.max_items:
                        break

            except httpx.HTTPError as e:
                self.logger.error("hackernews_api_error", error=str(e))
                raise

        # Sort by engagement (points + comments)
        items.sort(key=lambda x: x.engagement_score + x.comment_count, reverse=True)

        return items[:self.max_items]

    async def _parse_hit(
        self,
        hit: dict,
        client: httpx.AsyncClient
    ) -> Optional[ContentItem]:
        """
        Parse an Algolia search hit into a ContentItem.

        Args:
            hit: Raw hit from Algolia API
            client: HTTP client for additional requests

        Returns:
            ContentItem or None if parsing fails
        """
        try:
            # Extract basic info
            story_id = hit.get("objectID", "")
            title = hit.get("title", "")
            url = hit.get("url", "")
            points = hit.get("points", 0)
            num_comments = hit.get("num_comments", 0)
            author = hit.get("author", "")
            created_at = hit.get("created_at_i", 0)

            # If no URL, it's a text post - link to HN
            if not url:
                url = f"https://news.ycombinator.com/item?id={story_id}"

            # Get story text if available (for Show HN, Ask HN, etc.)
            story_text = hit.get("story_text", "") or ""

            # Try to get additional context from top comments
            description = story_text
            linked_urls = self._extract_urls(story_text)

            # Optionally fetch top comments for more context
            if num_comments > 0:
                try:
                    comment_urls = await self._fetch_comment_links(story_id, client)
                    linked_urls.extend(comment_urls)
                except Exception:
                    pass  # Comments are optional context

            # Parse timestamp
            timestamp = datetime.fromtimestamp(created_at, tz=timezone.utc) if created_at else None

            return ContentItem(
                id=f"hn_{story_id}",
                source=self.source,
                title=title,
                url=url,
                description=description[:1000] if description else "",
                author=author,
                timestamp=timestamp,
                engagement_score=points,
                comment_count=num_comments,
                linked_urls=list(set(linked_urls)),
                raw_data=hit,
            )

        except Exception as e:
            self.logger.warning("parse_hit_failed", hit_id=hit.get("objectID"), error=str(e))
            return None

    async def _fetch_comment_links(
        self,
        story_id: str,
        client: httpx.AsyncClient,
        max_comments: int = 5
    ) -> List[str]:
        """
        Fetch links from top comments on a story.

        Args:
            story_id: HN story ID
            client: HTTP client
            max_comments: Maximum comments to check

        Returns:
            List of URLs found in comments
        """
        urls: List[str] = []

        try:
            # Get story to find comment IDs
            response = await client.get(self.ITEM_URL.format(story_id))
            if response.status_code != 200:
                return urls

            story = response.json()
            if not story:
                return urls

            kids = story.get("kids", [])[:max_comments]

            # Fetch comments concurrently
            tasks = [self._fetch_comment(kid, client) for kid in kids]
            comments = await asyncio.gather(*tasks, return_exceptions=True)

            for comment in comments:
                if isinstance(comment, dict) and comment.get("text"):
                    comment_urls = self._extract_urls(comment["text"])
                    urls.extend(comment_urls)

        except Exception as e:
            self.logger.debug("fetch_comments_failed", story_id=story_id, error=str(e))

        return urls

    async def _fetch_comment(self, comment_id: int, client: httpx.AsyncClient) -> Optional[dict]:
        """Fetch a single comment by ID."""
        try:
            response = await client.get(self.ITEM_URL.format(comment_id))
            if response.status_code == 200:
                return response.json()
        except Exception:
            pass
        return None


async def test_scraper():
    """Test the Hacker News scraper."""
    from config import load_config

    config = load_config()
    scraper = HackerNewsScraper(config.hackernews)
    items = await scraper.fetch()

    print(f"Fetched {len(items)} items from Hacker News")
    for item in items[:5]:
        print(f"  - [{item.engagement_score}] {item.title}")
        print(f"    URL: {item.url}")
        print(f"    Comments: {item.comment_count}")
        print()


if __name__ == "__main__":
    asyncio.run(test_scraper())

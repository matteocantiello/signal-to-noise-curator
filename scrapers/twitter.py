"""
Twitter/X scraper using multiple fallback methods.

Since the official Twitter API is restrictive, we use alternative methods:
1. Nitter RSS feeds (public instances)
2. Firecrawl API (if API key provided)
3. RSS bridges

This module gracefully falls back between methods based on availability.
"""

import asyncio
import re
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urljoin
import httpx
import feedparser

from .base import BaseScraper, ContentItem, ContentSource
from config import TwitterConfig


class TwitterScraper(BaseScraper):
    """
    Multi-method Twitter/X scraper.

    Attempts to fetch tweets from monitored accounts using various methods
    due to Twitter API restrictions.
    """

    # List of public Nitter instances (update as needed)
    NITTER_INSTANCES = [
        "https://nitter.privacydev.net",
        "https://nitter.poast.org",
        "https://nitter.lunar.icu",
        "https://nitter.1d4.us",
    ]

    def __init__(self, config: TwitterConfig):
        super().__init__(config)
        self.accounts = config.accounts
        self.firecrawl_api_key = config.firecrawl_api_key
        self.nitter_instance = config.nitter_instance
        self.max_items = config.max_items

    @property
    def source(self) -> ContentSource:
        return ContentSource.TWITTER

    async def fetch(self) -> List[ContentItem]:
        """
        Fetch tweets from monitored accounts.

        Tries multiple methods in order of preference:
        1. Firecrawl (if API key available)
        2. Nitter RSS
        3. RSS bridge services
        """
        if not self.accounts:
            self.logger.warning("no_twitter_accounts_configured")
            return []

        items: List[ContentItem] = []

        # Try Firecrawl first if API key available
        if self.firecrawl_api_key:
            try:
                items = await self._fetch_via_firecrawl()
                if items:
                    self.logger.info("twitter_fetch_via_firecrawl", count=len(items))
                    return items[:self.max_items]
            except Exception as e:
                self.logger.warning("firecrawl_failed", error=str(e))

        # Fall back to Nitter RSS
        try:
            items = await self._fetch_via_nitter()
            if items:
                self.logger.info("twitter_fetch_via_nitter", count=len(items))
                return items[:self.max_items]
        except Exception as e:
            self.logger.warning("nitter_failed", error=str(e))

        # Fall back to RSSHub bridge
        try:
            items = await self._fetch_via_rsshub()
            if items:
                self.logger.info("twitter_fetch_via_rsshub", count=len(items))
                return items[:self.max_items]
        except Exception as e:
            self.logger.warning("rsshub_failed", error=str(e))

        self.logger.error("all_twitter_methods_failed")
        return []

    async def _fetch_via_firecrawl(self) -> List[ContentItem]:
        """
        Fetch tweets using Firecrawl API.

        Firecrawl can scrape Twitter pages and return structured data.
        """
        items: List[ContentItem] = []

        try:
            from firecrawl import FirecrawlApp

            app = FirecrawlApp(api_key=self.firecrawl_api_key)

            for account in self.accounts:
                try:
                    url = f"https://x.com/{account}"
                    # New Firecrawl API uses scrape() not scrape_url()
                    result = app.scrape(
                        url,
                        formats=["markdown"],
                    )

                    # Handle both dict and object responses
                    markdown = None
                    if isinstance(result, dict):
                        markdown = result.get("markdown")
                    elif hasattr(result, "markdown"):
                        markdown = result.markdown

                    if markdown:
                        parsed_items = self._parse_firecrawl_result(
                            {"markdown": markdown}, account
                        )
                        items.extend(parsed_items)

                    await asyncio.sleep(1)  # Rate limiting

                except Exception as e:
                    self.logger.warning(
                        "firecrawl_account_failed",
                        account=account,
                        error=str(e)
                    )

        except ImportError:
            self.logger.warning("firecrawl_not_installed")
            raise

        return items

    def _parse_firecrawl_result(self, result: dict, account: str) -> List[ContentItem]:
        """Parse Firecrawl scrape result into ContentItems."""
        items: List[ContentItem] = []
        markdown = result.get("markdown", "")

        # Simple tweet extraction from markdown
        # This is a basic parser - Firecrawl output format may vary
        tweet_pattern = r"(?:^|\n)(.{20,280}?)(?:\n|$)"
        matches = re.findall(tweet_pattern, markdown)

        for i, tweet_text in enumerate(matches[:10]):
            tweet_text = tweet_text.strip()
            if len(tweet_text) < 20:
                continue

            # Extract URLs from tweet
            urls = self._extract_urls(tweet_text)

            items.append(ContentItem(
                id=f"tw_{account}_{i}_{hash(tweet_text) % 10000}",
                source=self.source,
                title=f"@{account}",
                url=f"https://twitter.com/{account}",
                description=tweet_text,
                author=account,
                timestamp=datetime.now(timezone.utc),
                engagement_score=0,  # Not available via scraping
                comment_count=0,
                linked_urls=urls,
                raw_data={"source_method": "firecrawl"},
            ))

        return items

    async def _fetch_via_nitter(self) -> List[ContentItem]:
        """
        Fetch tweets via Nitter RSS feeds.

        Nitter is an alternative Twitter frontend with RSS support.
        """
        items: List[ContentItem] = []
        working_instance = await self._find_working_nitter()

        if not working_instance:
            raise Exception("No working Nitter instance found")

        async with httpx.AsyncClient(timeout=30.0) as client:
            for account in self.accounts:
                try:
                    account_items = await self._fetch_nitter_feed(
                        account, working_instance, client
                    )
                    items.extend(account_items)
                    await asyncio.sleep(0.5)  # Be nice to public instances
                except Exception as e:
                    self.logger.warning(
                        "nitter_account_failed",
                        account=account,
                        error=str(e)
                    )

        return items

    async def _find_working_nitter(self) -> Optional[str]:
        """Find a working Nitter instance."""
        instances_to_try = [self.nitter_instance] + self.NITTER_INSTANCES

        async with httpx.AsyncClient(timeout=10.0) as client:
            for instance in instances_to_try:
                try:
                    response = await client.get(instance)
                    if response.status_code == 200:
                        self.logger.info("nitter_instance_found", instance=instance)
                        return instance
                except Exception:
                    continue

        return None

    async def _fetch_nitter_feed(
        self,
        account: str,
        instance: str,
        client: httpx.AsyncClient
    ) -> List[ContentItem]:
        """Fetch RSS feed for a single account from Nitter."""
        items: List[ContentItem] = []

        # Nitter RSS URL format
        rss_url = urljoin(instance, f"/{account}/rss")

        try:
            response = await client.get(rss_url)
            if response.status_code != 200:
                return items

            # Parse RSS feed
            feed = feedparser.parse(response.text)

            for entry in feed.entries[:15]:  # Limit per account
                item = self._parse_nitter_entry(entry, account)
                if item:
                    items.append(item)

        except Exception as e:
            self.logger.warning("nitter_feed_parse_failed", account=account, error=str(e))

        return items

    def _parse_nitter_entry(self, entry: dict, account: str) -> Optional[ContentItem]:
        """Parse a Nitter RSS entry into a ContentItem."""
        try:
            title = entry.get("title", "")[:100]
            link = entry.get("link", "")
            summary = entry.get("summary", "")
            published = entry.get("published_parsed")

            # Clean up summary (remove HTML)
            if summary:
                summary = re.sub(r"<[^>]+>", "", summary)
                summary = summary.strip()[:500]

            # Parse timestamp
            timestamp = None
            if published:
                try:
                    timestamp = datetime(*published[:6], tzinfo=timezone.utc)
                except Exception:
                    pass

            # Convert Nitter link to Twitter link
            if "nitter" in link.lower():
                link = link.replace(
                    link.split("/")[2],
                    "twitter.com"
                )

            # Extract URLs from content
            urls = self._extract_urls(summary)

            return ContentItem(
                id=f"tw_{account}_{hash(link) % 100000}",
                source=self.source,
                title=f"@{account}: {title}" if title else f"@{account}",
                url=link,
                description=summary,
                author=account,
                timestamp=timestamp,
                engagement_score=0,
                comment_count=0,
                linked_urls=urls,
                raw_data={"source_method": "nitter"},
            )

        except Exception as e:
            self.logger.warning("parse_nitter_entry_failed", error=str(e))
            return None

    async def _fetch_via_rsshub(self) -> List[ContentItem]:
        """
        Fetch tweets via RSSHub bridge.

        RSSHub is an open-source RSS feed generator.
        Public instance: rsshub.app (may have rate limits)
        """
        items: List[ContentItem] = []

        # RSSHub public instances
        rsshub_instances = [
            "https://rsshub.app",
            "https://rsshub.rssforever.com",
        ]

        async with httpx.AsyncClient(timeout=30.0) as client:
            for instance in rsshub_instances:
                try:
                    for account in self.accounts:
                        rss_url = f"{instance}/twitter/user/{account}"
                        response = await client.get(rss_url)

                        if response.status_code == 200:
                            feed = feedparser.parse(response.text)
                            for entry in feed.entries[:10]:
                                item = self._parse_rsshub_entry(entry, account)
                                if item:
                                    items.append(item)

                        await asyncio.sleep(0.5)

                    if items:
                        return items

                except Exception as e:
                    self.logger.warning("rsshub_instance_failed", instance=instance, error=str(e))
                    continue

        return items

    def _parse_rsshub_entry(self, entry: dict, account: str) -> Optional[ContentItem]:
        """Parse an RSSHub entry into a ContentItem."""
        # Similar to Nitter parsing
        return self._parse_nitter_entry(entry, account)


async def test_scraper():
    """Test the Twitter scraper."""
    from config import load_config

    config = load_config()

    # Add some test accounts if none configured
    if not config.twitter.accounts:
        config.twitter.accounts = ["kaboraminski", "AndrewYNg"]

    scraper = TwitterScraper(config.twitter)
    items = await scraper.fetch()

    print(f"Fetched {len(items)} items from Twitter")
    for item in items[:5]:
        print(f"  - {item.title}")
        print(f"    {item.description[:100]}...")
        print(f"    Links: {item.linked_urls[:2]}")
        print()


if __name__ == "__main__":
    asyncio.run(test_scraper())

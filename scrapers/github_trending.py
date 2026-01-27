"""
GitHub Trending scraper.

Scrapes GitHub's trending page since there's no official API for trending repos.
"""

import asyncio
import re
from datetime import datetime, timezone
from typing import List, Optional
import httpx
from bs4 import BeautifulSoup

from .base import BaseScraper, ContentItem, ContentSource
from config import GitHubConfig


class GitHubTrendingScraper(BaseScraper):
    """
    Scraper for GitHub Trending repositories.

    GitHub doesn't have an official API for trending, so we scrape the
    trending page and parse the HTML. We also use the GitHub API for
    additional repository details.
    """

    TRENDING_URL = "https://github.com/trending/{language}"
    REPO_API_URL = "https://api.github.com/repos/{owner}/{repo}"

    def __init__(self, config: GitHubConfig):
        super().__init__(config)
        self.languages = config.languages
        self.since = config.since
        self.max_items = config.max_items

    @property
    def source(self) -> ContentSource:
        return ContentSource.GITHUB

    async def fetch(self) -> List[ContentItem]:
        """
        Fetch trending repositories across configured languages.

        Returns combined and deduplicated list of trending repos.
        """
        items: List[ContentItem] = []
        seen_repos = set()

        async with httpx.AsyncClient(timeout=30.0) as client:
            # Fetch trending for each language
            for language in self.languages:
                try:
                    language_items = await self._fetch_language(language, client)
                    for item in language_items:
                        if item.id not in seen_repos:
                            seen_repos.add(item.id)
                            items.append(item)
                except Exception as e:
                    self.logger.warning(
                        "github_language_fetch_failed",
                        language=language,
                        error=str(e)
                    )

            # Also fetch overall trending
            try:
                overall_items = await self._fetch_language("", client)
                for item in overall_items:
                    if item.id not in seen_repos:
                        seen_repos.add(item.id)
                        items.append(item)
            except Exception as e:
                self.logger.warning("github_overall_fetch_failed", error=str(e))

        # Sort by stars
        items.sort(key=lambda x: x.engagement_score, reverse=True)

        return items[:self.max_items]

    async def _fetch_language(
        self,
        language: str,
        client: httpx.AsyncClient
    ) -> List[ContentItem]:
        """
        Fetch trending repos for a specific language.

        Args:
            language: Programming language (empty string for overall)
            client: HTTP client

        Returns:
            List of ContentItem objects
        """
        items: List[ContentItem] = []

        # Build URL
        if language:
            url = self.TRENDING_URL.format(language=language.lower())
        else:
            url = "https://github.com/trending"

        params = {"since": self.since}

        try:
            response = await client.get(url, params=params)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "lxml")
            repo_articles = soup.select("article.Box-row")

            for article in repo_articles[:25]:  # Limit per language
                item = self._parse_repo_article(article, language)
                if item:
                    items.append(item)

        except httpx.HTTPError as e:
            self.logger.error(
                "github_trending_error",
                language=language,
                error=str(e)
            )
            raise

        return items

    def _parse_repo_article(
        self,
        article: BeautifulSoup,
        language: str
    ) -> Optional[ContentItem]:
        """
        Parse a trending repo article element.

        Args:
            article: BeautifulSoup article element
            language: Language category

        Returns:
            ContentItem or None
        """
        try:
            # Get repo name and URL
            h2 = article.select_one("h2")
            if not h2:
                return None

            a_tag = h2.select_one("a")
            if not a_tag:
                return None

            repo_path = a_tag.get("href", "").strip("/")
            if not repo_path or "/" not in repo_path:
                return None

            owner, repo = repo_path.split("/", 1)
            url = f"https://github.com/{repo_path}"

            # Get description
            p_tag = article.select_one("p")
            description = p_tag.get_text(strip=True) if p_tag else ""

            # Get star count
            stars = 0
            star_link = article.select_one('a[href$="/stargazers"]')
            if star_link:
                star_text = star_link.get_text(strip=True).replace(",", "")
                try:
                    stars = int(star_text)
                except ValueError:
                    pass

            # Get today's stars
            today_stars = 0
            star_today_span = article.select_one("span.d-inline-block.float-sm-right")
            if star_today_span:
                match = re.search(r"([\d,]+)\s+stars?\s+today", star_today_span.get_text())
                if match:
                    try:
                        today_stars = int(match.group(1).replace(",", ""))
                    except ValueError:
                        pass

            # Get language
            repo_language = language
            lang_span = article.select_one("span[itemprop='programmingLanguage']")
            if lang_span:
                repo_language = lang_span.get_text(strip=True)

            # Build title
            title = f"{owner}/{repo}"
            if repo_language:
                title = f"[{repo_language}] {title}"

            return ContentItem(
                id=f"gh_{owner}_{repo}",
                source=self.source,
                title=title,
                url=url,
                description=description[:500] if description else "",
                author=owner,
                timestamp=datetime.now(timezone.utc),  # Trending = recent
                engagement_score=stars,
                comment_count=today_stars,  # Using for "today's stars"
                linked_urls=[url],
                has_github_link=True,
                raw_data={
                    "owner": owner,
                    "repo": repo,
                    "language": repo_language,
                    "stars": stars,
                    "today_stars": today_stars,
                },
            )

        except Exception as e:
            self.logger.warning("parse_repo_failed", error=str(e))
            return None

    async def fetch_repo_details(
        self,
        owner: str,
        repo: str,
        client: httpx.AsyncClient
    ) -> Optional[dict]:
        """
        Fetch additional repository details from GitHub API.

        Args:
            owner: Repository owner
            repo: Repository name
            client: HTTP client

        Returns:
            Repository data dict or None
        """
        try:
            url = self.REPO_API_URL.format(owner=owner, repo=repo)
            response = await client.get(url)

            if response.status_code == 200:
                return response.json()

        except Exception as e:
            self.logger.debug("repo_details_failed", owner=owner, repo=repo, error=str(e))

        return None


async def test_scraper():
    """Test the GitHub Trending scraper."""
    from config import load_config

    config = load_config()
    scraper = GitHubTrendingScraper(config.github)
    items = await scraper.fetch()

    print(f"Fetched {len(items)} items from GitHub Trending")
    for item in items[:10]:
        print(f"  - [{item.engagement_score}*] {item.title}")
        print(f"    {item.description[:80]}...")
        print(f"    Today: +{item.comment_count} stars")
        print()


if __name__ == "__main__":
    asyncio.run(test_scraper())

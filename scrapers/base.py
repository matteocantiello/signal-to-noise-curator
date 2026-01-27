"""
Base scraper interface and common data structures.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional, Dict, Any
import structlog

logger = structlog.get_logger()


class ContentSource(Enum):
    """Enumeration of content sources."""
    HACKER_NEWS = "hackernews"
    GITHUB = "github"
    TWITTER = "twitter"


@dataclass
class ContentItem:
    """
    Represents a single piece of content from any source.
    This is the common data structure passed through the pipeline.
    """
    # Core identifiers
    id: str
    source: ContentSource

    # Content
    title: str
    url: str
    description: str = ""

    # Metadata
    author: Optional[str] = None
    timestamp: Optional[datetime] = None
    engagement_score: int = 0  # likes, upvotes, stars, etc.
    comment_count: int = 0

    # Links for validation
    linked_urls: List[str] = field(default_factory=list)
    has_github_link: bool = False
    has_paper_link: bool = False

    # Processing fields (filled by filter)
    relevance_score: Optional[int] = None
    summary: Optional[str] = None
    hype_check: Optional[str] = None
    is_validated: bool = False

    # Raw data for debugging
    raw_data: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """Post-initialization processing."""
        # Check for GitHub links
        all_urls = [self.url] + self.linked_urls
        self.has_github_link = any("github.com" in u for u in all_urls)

        # Check for paper links
        paper_domains = ["arxiv.org", "openreview.net", "acm.org", "ieee.org"]
        self.has_paper_link = any(
            any(domain in u for domain in paper_domains)
            for u in all_urls
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "source": self.source.value,
            "title": self.title,
            "url": self.url,
            "description": self.description,
            "author": self.author,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "engagement_score": self.engagement_score,
            "comment_count": self.comment_count,
            "linked_urls": self.linked_urls,
            "has_github_link": self.has_github_link,
            "has_paper_link": self.has_paper_link,
            "relevance_score": self.relevance_score,
            "summary": self.summary,
            "hype_check": self.hype_check,
            "is_validated": self.is_validated,
        }


class BaseScraper(ABC):
    """
    Abstract base class for all content scrapers.
    Implement this interface to add new data sources.
    """

    def __init__(self, config: Any):
        """
        Initialize the scraper with configuration.

        Args:
            config: Source-specific configuration object
        """
        self.config = config
        self.logger = structlog.get_logger(scraper=self.__class__.__name__)

    @property
    @abstractmethod
    def source(self) -> ContentSource:
        """Return the content source type."""
        pass

    @abstractmethod
    async def fetch(self) -> List[ContentItem]:
        """
        Fetch content items from the source.

        Returns:
            List of ContentItem objects
        """
        pass

    async def fetch_with_retry(self, max_retries: int = 3) -> List[ContentItem]:
        """
        Fetch with automatic retry on failure.

        Args:
            max_retries: Maximum number of retry attempts

        Returns:
            List of ContentItem objects
        """
        import asyncio

        for attempt in range(max_retries):
            try:
                items = await self.fetch()
                self.logger.info(
                    "fetch_complete",
                    source=self.source.value,
                    item_count=len(items),
                    attempt=attempt + 1
                )
                return items
            except Exception as e:
                self.logger.warning(
                    "fetch_failed",
                    source=self.source.value,
                    attempt=attempt + 1,
                    error=str(e)
                )
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)  # Exponential backoff
                else:
                    self.logger.error(
                        "fetch_exhausted_retries",
                        source=self.source.value,
                        error=str(e)
                    )
                    return []

        return []

    def _extract_urls(self, text: str) -> List[str]:
        """
        Extract URLs from text content.

        Args:
            text: Text that may contain URLs

        Returns:
            List of extracted URLs
        """
        import re

        url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
        urls = re.findall(url_pattern, text)

        # Clean up URLs (remove trailing punctuation)
        cleaned = []
        for url in urls:
            url = url.rstrip(".,;:!?)")
            if url:
                cleaned.append(url)

        return list(set(cleaned))  # Deduplicate

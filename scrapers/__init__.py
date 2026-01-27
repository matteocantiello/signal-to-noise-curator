"""
Scrapers module for data source aggregation.
"""

from .base import BaseScraper, ContentItem
from .hackernews import HackerNewsScraper
from .github_trending import GitHubTrendingScraper
from .twitter import TwitterScraper

__all__ = [
    "BaseScraper",
    "ContentItem",
    "HackerNewsScraper",
    "GitHubTrendingScraper",
    "TwitterScraper",
]

#!/usr/bin/env python3
"""
Signal-to-Noise Curator - Main Entry Point

Daily aggregator for high-signal tech/AI news with LLM-powered filtering.
"""

import asyncio
import sys
from datetime import datetime, timezone
from typing import List, Optional
import click
import structlog

from config import load_config, Config
from scrapers import (
    HackerNewsScraper,
    GitHubTrendingScraper,
    TwitterScraper,
    ContentItem,
)
from filters import HypeSlayer, FilterResult
from writers import GoogleDocsWriter


# Configure structured logging
def configure_logging(verbose: bool = False, log_level: str = "INFO"):
    """Configure structlog for the application."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.dev.ConsoleRenderer(colors=True)
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(__import__("logging"), "DEBUG" if verbose else log_level)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


logger = structlog.get_logger()


class SignalToNoiseCurator:
    """
    Main curator class that orchestrates the pipeline.

    Pipeline:
    1. Fetch content from multiple sources (parallel)
    2. Filter and score with LLM (Hype-Slayer)
    3. Write digest to Google Docs
    """

    def __init__(self, config: Config, credentials_json: Optional[str] = None):
        """
        Initialize the curator.

        Args:
            config: Application configuration
            credentials_json: Optional Google credentials JSON (for CI/CD)
        """
        self.config = config
        self.credentials_json = credentials_json
        self.logger = structlog.get_logger(component="Curator")

        # Initialize components
        self.scrapers = self._init_scrapers()
        self.filter = HypeSlayer(config)
        self.writer = None  # Lazy init to avoid auth on dry run

    def _init_scrapers(self) -> dict:
        """Initialize all scrapers."""
        scrapers = {
            "hackernews": HackerNewsScraper(self.config.hackernews),
            "github": GitHubTrendingScraper(self.config.github),
        }

        # Only add Twitter if accounts are configured
        if self.config.twitter.accounts:
            scrapers["twitter"] = TwitterScraper(self.config.twitter)

        return scrapers

    async def run(
        self,
        sources: Optional[List[str]] = None,
        dry_run: bool = False
    ) -> bool:
        """
        Run the full curation pipeline.

        Args:
            sources: Optional list of sources to use (default: all)
            dry_run: If True, don't write to Google Docs

        Returns:
            True if successful
        """
        start_time = datetime.now(timezone.utc)
        self.logger.info(
            "curator_starting",
            sources=sources or list(self.scrapers.keys()),
            dry_run=dry_run
        )

        # Step 1: Fetch content from all sources
        all_items = await self._fetch_all_sources(sources)

        if not all_items:
            self.logger.warning("no_items_fetched")
            return False

        self.logger.info("fetch_complete", total_items=len(all_items))

        # Step 2: Filter and score with LLM
        results = await self.filter.filter_items(
            all_items,
            concurrency=self.config.max_concurrent_requests
        )

        if not results:
            self.logger.warning("no_items_passed_filter")
            return False

        self.logger.info(
            "filter_complete",
            passed_items=len(results),
            filter_rate=f"{len(results)/len(all_items)*100:.1f}%"
        )

        # Step 3: Write to Google Docs
        if not dry_run:
            if not self.writer:
                self.writer = GoogleDocsWriter(
                    self.config.google,
                    credentials_json=self.credentials_json
                )

            success = self.writer.write_digest(results)
            if success:
                self.logger.info(
                    "digest_written",
                    url=self.writer.get_document_url()
                )
            else:
                self.logger.error("digest_write_failed")
                return False
        else:
            # Print dry run output
            self._print_dry_run(results)

        # Log summary
        elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
        self.logger.info(
            "curator_complete",
            elapsed_seconds=f"{elapsed:.1f}",
            items_processed=len(all_items),
            items_included=len(results)
        )

        return True

    async def _fetch_all_sources(
        self,
        sources: Optional[List[str]] = None
    ) -> List[ContentItem]:
        """
        Fetch content from all (or specified) sources in parallel.

        Args:
            sources: Optional list of source names to fetch from

        Returns:
            Combined list of ContentItem objects
        """
        active_scrapers = self.scrapers
        if sources:
            active_scrapers = {
                k: v for k, v in self.scrapers.items()
                if k in sources
            }

        # Fetch from all sources concurrently
        tasks = [
            scraper.fetch_with_retry()
            for scraper in active_scrapers.values()
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Combine and deduplicate
        all_items: List[ContentItem] = []
        seen_urls = set()

        for i, result in enumerate(results):
            source_name = list(active_scrapers.keys())[i]

            if isinstance(result, Exception):
                self.logger.error(
                    "scraper_failed",
                    source=source_name,
                    error=str(result)
                )
                continue

            for item in result:
                # Deduplicate by URL
                if item.url not in seen_urls:
                    seen_urls.add(item.url)
                    all_items.append(item)

            self.logger.info(
                "source_fetched",
                source=source_name,
                item_count=len(result)
            )

        return all_items

    def _print_dry_run(self, results: List[FilterResult]):
        """Print results for dry run mode."""
        from rich.console import Console
        from rich.panel import Panel
        from rich.table import Table

        console = Console()

        # Summary table
        table = Table(title="Digest Summary")
        table.add_column("Source", style="cyan")
        table.add_column("Title", style="green")
        table.add_column("Score", justify="center")

        for result in results:
            table.add_row(
                result.item.source.value,
                result.item.title[:50] + "..." if len(result.item.title) > 50 else result.item.title,
                f"{result.score}/10"
            )

        console.print(table)
        console.print()

        # Detailed output
        console.print(Panel("[bold]Detailed Digest Output[/bold]", style="blue"))

        if self.writer is None:
            # Create temporary writer for dry run display
            self.writer = GoogleDocsWriter.__new__(GoogleDocsWriter)
            self.writer.config = self.config.google
            self.writer.logger = self.logger

        self.writer._print_dry_run(results)


@click.command()
@click.option(
    "--dry-run",
    is_flag=True,
    help="Don't write to Google Docs, just print output"
)
@click.option(
    "--verbose", "-v",
    is_flag=True,
    help="Enable verbose logging"
)
@click.option(
    "--sources",
    type=str,
    help="Comma-separated list of sources (hackernews,github,twitter)"
)
@click.option(
    "--credentials-json",
    type=str,
    envvar="GOOGLE_CREDENTIALS_JSON",
    help="Google credentials JSON string (for CI/CD)"
)
def main(
    dry_run: bool,
    verbose: bool,
    sources: Optional[str],
    credentials_json: Optional[str]
):
    """
    Signal-to-Noise Curator - Daily tech news digest.

    Aggregates high-signal content from Hacker News, GitHub, and Twitter,
    filters with LLM analysis, and writes to Google Docs.
    """
    # Load configuration
    config = load_config()

    # Override with CLI flags
    if dry_run:
        config.dry_run = True
    if verbose:
        config.verbose = True

    # Configure logging
    configure_logging(verbose=config.verbose, log_level=config.log_level)

    # Parse sources
    source_list = None
    if sources:
        source_list = [s.strip() for s in sources.split(",")]

    # Validate configuration
    if not config.dry_run and not config.google.doc_id:
        click.echo("Error: GOOGLE_DOC_ID not configured. Use --dry-run or set in .env", err=True)
        sys.exit(1)

    if not config.llm.anthropic_api_key and not config.llm.openai_api_key:
        click.echo("Error: No LLM API key configured. Set ANTHROPIC_API_KEY or OPENAI_API_KEY", err=True)
        sys.exit(1)

    # Run curator
    curator = SignalToNoiseCurator(config, credentials_json=credentials_json)

    try:
        success = asyncio.run(curator.run(
            sources=source_list,
            dry_run=config.dry_run
        ))
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        click.echo("\nInterrupted by user")
        sys.exit(130)
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        if verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

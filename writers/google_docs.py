"""
Google Docs writer for daily digest output.

Handles authentication and document updates via Google Docs API.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
import structlog

from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from filters.hype_slayer import FilterResult
from config import GoogleConfig

logger = structlog.get_logger()


# OAuth scopes needed
SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive.file",
]


class GoogleDocsWriter:
    """
    Writes daily digest to Google Docs.

    Supports both service account and OAuth authentication.
    """

    def __init__(self, config: GoogleConfig, credentials_json: Optional[str] = None):
        """
        Initialize the Google Docs writer.

        Args:
            config: GoogleConfig with doc_id and credentials_path
            credentials_json: Optional JSON string of credentials (for CI/CD)
        """
        self.config = config
        self.doc_id = config.doc_id
        self.credentials_json = credentials_json
        self.logger = structlog.get_logger(component="GoogleDocsWriter")

        # Initialize credentials and service
        self.credentials = None
        self.service = None
        self._authenticate()

    def _authenticate(self):
        """Authenticate with Google APIs."""
        try:
            if self.credentials_json:
                # Use credentials from JSON string (CI/CD environment)
                creds_data = json.loads(self.credentials_json)
                self.credentials = service_account.Credentials.from_service_account_info(
                    creds_data,
                    scopes=SCOPES
                )
            elif self.config.use_oauth:
                # Use OAuth flow for personal accounts
                self.credentials = self._oauth_flow()
            else:
                # Use service account credentials file
                self.credentials = service_account.Credentials.from_service_account_file(
                    str(self.config.credentials_path),
                    scopes=SCOPES
                )

            # Build the Docs service
            self.service = build("docs", "v1", credentials=self.credentials)
            self.logger.info("google_docs_authenticated")

        except Exception as e:
            self.logger.error("google_auth_failed", error=str(e))
            raise

    def _oauth_flow(self) -> Credentials:
        """
        Run OAuth flow for personal Google accounts.

        Returns Credentials object.
        """
        creds = None
        token_path = Path("token.json")

        # Check for existing token
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

        # Refresh or get new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                # Need OAuth client credentials file
                client_secrets_path = self.config.credentials_path
                if not client_secrets_path.exists():
                    raise FileNotFoundError(
                        f"OAuth client secrets not found at {client_secrets_path}. "
                        "Download from Google Cloud Console > Credentials > OAuth 2.0 Client IDs"
                    )

                flow = InstalledAppFlow.from_client_secrets_file(
                    str(client_secrets_path), SCOPES
                )
                creds = flow.run_local_server(port=0)

            # Save token for future runs
            with open(token_path, "w") as f:
                f.write(creds.to_json())

        return creds

    def write_digest(
        self,
        results: List[FilterResult],
        dry_run: bool = False
    ) -> bool:
        """
        Write daily digest to Google Doc.

        Args:
            results: List of FilterResult objects to include
            dry_run: If True, print content but don't write

        Returns:
            True if successful
        """
        if not results:
            self.logger.warning("no_results_to_write")
            return False

        # Build document content
        requests = self._build_document_requests(results)

        if dry_run:
            self._print_dry_run(results)
            return True

        try:
            # Get current document to find insert position
            doc = self.service.documents().get(documentId=self.doc_id).execute()
            end_index = doc.get("body", {}).get("content", [{}])[-1].get("endIndex", 1)

            # Insert at the beginning (after any existing header)
            # We'll insert at index 1 to put new content at top
            self.service.documents().batchUpdate(
                documentId=self.doc_id,
                body={"requests": requests}
            ).execute()

            self.logger.info(
                "digest_written",
                doc_id=self.doc_id,
                item_count=len(results)
            )
            return True

        except HttpError as e:
            self.logger.error("google_docs_write_failed", error=str(e))
            return False

    def _build_document_requests(self, results: List[FilterResult]) -> List[dict]:
        """
        Build Google Docs API requests for the digest.

        Returns list of request objects for batchUpdate.
        """
        requests = []
        insert_index = 1  # Insert at beginning

        # Build content string first, then create requests
        now = datetime.now(timezone.utc)
        date_str = now.strftime("%B %d, %Y")

        # Header section
        header = f"\n{'═' * 60}\n📅 Daily Tech Digest - {date_str}\n{'═' * 60}\n\n"

        # Insert header
        requests.append({
            "insertText": {
                "location": {"index": insert_index},
                "text": header
            }
        })
        insert_index += len(header)

        # Add each item
        for result in results:
            item = result.item
            source_emoji = {
                "hackernews": "📰",
                "github": "🐙",
                "twitter": "🐦",
            }.get(item.source.value, "📌")

            # Item header with title
            item_header = f"▸ {item.title} (Score: {result.score}/10)\n"

            # URL on its own line
            url_line = f"  {item.url}\n\n"

            # Summary
            summary_text = f"  Summary: {result.summary}\n\n"

            # Hype check
            hype_text = f"  Hype Check: ✓ {result.hype_check}\n\n"

            # Separator
            separator = f"{'─' * 60}\n\n"

            # Combine item text
            item_text = item_header + url_line + summary_text + hype_text + separator

            # Insert item text
            requests.append({
                "insertText": {
                    "location": {"index": insert_index},
                    "text": item_text
                }
            })

            # Track position for link formatting
            title_start = insert_index + 2  # After "▸ "
            title_end = title_start + len(item.title)

            # Add link to title
            requests.append({
                "updateTextStyle": {
                    "range": {
                        "startIndex": title_start,
                        "endIndex": title_end
                    },
                    "textStyle": {
                        "link": {"url": item.url},
                        "bold": True
                    },
                    "fields": "link,bold"
                }
            })

            insert_index += len(item_text)

        # Add footer
        footer = f"\n[Generated by Signal-to-Noise Curator at {now.strftime('%H:%M UTC')}]\n\n"
        requests.append({
            "insertText": {
                "location": {"index": insert_index},
                "text": footer
            }
        })

        return requests

    def _print_dry_run(self, results: List[FilterResult]):
        """Print digest content for dry run mode."""
        from rich.console import Console
        from rich.panel import Panel
        from rich.markdown import Markdown

        console = Console()

        now = datetime.now(timezone.utc)
        date_str = now.strftime("%B %d, %Y")

        console.print(Panel(f"[bold]Daily Tech Digest - {date_str}[/bold]", style="blue"))
        console.print()

        for result in results:
            item = result.item
            console.print(f"[bold green]▸ {item.title}[/bold green] (Score: {result.score}/10)")
            console.print(f"  [link={item.url}]{item.url}[/link]")
            console.print()
            console.print(f"  [italic]Summary:[/italic] {result.summary}")
            console.print()
            console.print(f"  [italic]Hype Check:[/italic] ✓ {result.hype_check}")
            console.print()
            console.print("─" * 60)
            console.print()

        console.print(f"[dim][Generated at {now.strftime('%H:%M UTC')}][/dim]")

    def clear_document(self) -> bool:
        """
        Clear all content from the document.

        Useful for testing or resetting.
        """
        try:
            doc = self.service.documents().get(documentId=self.doc_id).execute()
            content = doc.get("body", {}).get("content", [])

            if len(content) <= 1:
                return True  # Already empty

            # Find the range to delete
            end_index = content[-1].get("endIndex", 1)

            if end_index > 1:
                requests = [{
                    "deleteContentRange": {
                        "range": {
                            "startIndex": 1,
                            "endIndex": end_index - 1
                        }
                    }
                }]

                self.service.documents().batchUpdate(
                    documentId=self.doc_id,
                    body={"requests": requests}
                ).execute()

            self.logger.info("document_cleared", doc_id=self.doc_id)
            return True

        except HttpError as e:
            self.logger.error("clear_document_failed", error=str(e))
            return False

    def get_document_url(self) -> str:
        """Get the URL to the Google Doc."""
        return f"https://docs.google.com/document/d/{self.doc_id}/edit"


def test_writer():
    """Test the Google Docs writer."""
    from config import load_config
    from scrapers.base import ContentItem, ContentSource
    from filters.hype_slayer import FilterResult

    config = load_config()

    if not config.google.doc_id:
        print("GOOGLE_DOC_ID not configured. Set it in .env file.")
        return

    # Create test results
    test_item = ContentItem(
        id="test_1",
        source=ContentSource.HACKER_NEWS,
        title="Test Item - NumPy 2.0 Performance",
        url="https://numpy.org/news/",
        description="Testing the digest writer",
        engagement_score=100,
        comment_count=50,
        relevance_score=8,
        summary="This is a test summary for the digest writer functionality.",
        hype_check="Verified: Has linked GitHub repository and benchmarks.",
    )

    test_result = FilterResult(
        item=test_item,
        passed=True,
        score=8,
        summary="This is a test summary for the digest writer functionality.",
        hype_check="Verified: Has linked GitHub repository and benchmarks.",
    )

    writer = GoogleDocsWriter(config.google)

    # Dry run first
    print("Dry run output:")
    writer.write_digest([test_result], dry_run=True)

    # Ask before actual write
    response = input("\nWrite to actual document? (y/N): ")
    if response.lower() == "y":
        success = writer.write_digest([test_result])
        print(f"Write {'succeeded' if success else 'failed'}")
        print(f"Document URL: {writer.get_document_url()}")


if __name__ == "__main__":
    test_writer()

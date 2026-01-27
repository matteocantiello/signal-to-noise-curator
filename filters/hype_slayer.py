"""
The Hype-Slayer: LLM-powered content filtering engine.

Evaluates content for:
- Technical depth and relevance
- Engagement bait detection
- Claim validation
- Interest matching
"""

import asyncio
import json
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple
import structlog

from scrapers.base import ContentItem
from config import (
    Config,
    INTERESTS,
    HYPE_PHRASES,
    CREDIBILITY_INDICATORS,
)

logger = structlog.get_logger()


@dataclass
class FilterResult:
    """Result of filtering a content item."""
    item: ContentItem
    passed: bool
    score: int
    summary: str
    hype_check: str
    rejection_reason: Optional[str] = None


class HypeSlayer:
    """
    LLM-powered content filter that separates signal from noise.

    Uses Claude or GPT to:
    1. Evaluate relevance to user interests
    2. Detect hype/engagement bait
    3. Validate claims (check for supporting evidence)
    4. Generate concise technical summaries
    5. Assign quality scores
    """

    def __init__(self, config: Config):
        self.config = config
        self.min_score = config.filter.min_score_threshold
        self.enable_validation = config.filter.enable_claim_validation
        self.logger = structlog.get_logger(component="HypeSlayer")

        # Initialize LLM client
        self._init_llm_client()

    def _init_llm_client(self):
        """Initialize the appropriate LLM client."""
        if self.config.llm.provider == "anthropic":
            import anthropic
            self.client = anthropic.Anthropic(
                api_key=self.config.llm.anthropic_api_key
            )
            self.model = self.config.llm.anthropic_model
            self._call_llm = self._call_anthropic
        else:
            import openai
            self.client = openai.OpenAI(
                api_key=self.config.llm.openai_api_key
            )
            self.model = self.config.llm.openai_model
            self._call_llm = self._call_openai

    async def filter_items(
        self,
        items: List[ContentItem],
        concurrency: int = 3
    ) -> List[FilterResult]:
        """
        Filter a list of content items.

        Args:
            items: List of ContentItem objects to evaluate
            concurrency: Number of concurrent LLM calls

        Returns:
            List of FilterResult objects for items that passed
        """
        # First, quick pre-filter based on hype phrases
        pre_filtered = []
        for item in items:
            hype_detected = self._quick_hype_check(item)
            if not hype_detected:
                pre_filtered.append(item)
            else:
                self.logger.debug(
                    "pre_filter_rejected",
                    item_id=item.id,
                    reason="hype_phrase_detected"
                )

        self.logger.info(
            "pre_filter_complete",
            original_count=len(items),
            remaining_count=len(pre_filtered)
        )

        # Process remaining items with LLM
        semaphore = asyncio.Semaphore(concurrency)
        results = []

        async def process_item(item: ContentItem) -> Optional[FilterResult]:
            async with semaphore:
                try:
                    return await self._evaluate_item(item)
                except Exception as e:
                    self.logger.error(
                        "evaluate_item_failed",
                        item_id=item.id,
                        error=str(e)
                    )
                    return None

        tasks = [process_item(item) for item in pre_filtered]
        all_results = await asyncio.gather(*tasks)

        # Filter and collect passed items
        for result in all_results:
            if result and result.passed:
                results.append(result)

        # Sort by score descending
        results.sort(key=lambda r: r.score, reverse=True)

        self.logger.info(
            "filter_complete",
            input_count=len(items),
            passed_count=len(results)
        )

        return results

    def _quick_hype_check(self, item: ContentItem) -> bool:
        """
        Quick regex-based hype detection before LLM evaluation.

        Returns True if hype detected (should reject).
        """
        text = f"{item.title} {item.description}".lower()

        for phrase in HYPE_PHRASES:
            if phrase.lower() in text:
                return True

        return False

    async def _evaluate_item(self, item: ContentItem) -> FilterResult:
        """
        Evaluate a single content item using LLM.

        Returns FilterResult with score, summary, and hype check.
        """
        # Build evaluation prompt
        prompt = self._build_evaluation_prompt(item)

        # Call LLM
        response = await self._call_llm(prompt)

        # Parse response
        score, summary, hype_check, rejection_reason = self._parse_evaluation(response)

        # Check if passed threshold
        passed = score >= self.min_score

        # Update the item with evaluation results
        item.relevance_score = score
        item.summary = summary
        item.hype_check = hype_check
        item.is_validated = "github" in hype_check.lower() or "paper" in hype_check.lower()

        return FilterResult(
            item=item,
            passed=passed,
            score=score,
            summary=summary,
            hype_check=hype_check,
            rejection_reason=rejection_reason if not passed else None,
        )

    def _build_evaluation_prompt(self, item: ContentItem) -> str:
        """Build the LLM evaluation prompt for an item."""
        interests_str = ", ".join(INTERESTS[:20])  # Limit for prompt size

        # Check what validation evidence is available
        has_evidence = []
        if item.has_github_link:
            has_evidence.append("GitHub repository link")
        if item.has_paper_link:
            has_evidence.append("Academic paper link")
        if item.linked_urls:
            has_evidence.append(f"{len(item.linked_urls)} external links")

        evidence_str = ", ".join(has_evidence) if has_evidence else "No external links"

        prompt = f"""You are a technical content curator for a research astrophysicist with expertise in HPC, AI/ML, and music technology. Evaluate the following content item.

## User Interests
{interests_str}

## Content to Evaluate
Title: {item.title}
URL: {item.url}
Source: {item.source.value}
Description: {item.description[:1000] if item.description else 'No description'}
Engagement: {item.engagement_score} points, {item.comment_count} comments
Available Evidence: {evidence_str}

## Evaluation Criteria
1. **Relevance (0-10)**: How relevant is this to the user's interests?
2. **Technical Depth (0-10)**: Does it contain substantive technical content?
3. **Signal Quality (0-10)**: Is this actionable information or just noise/hype?
4. **Credibility**: Are claims backed by code, papers, or benchmarks?

## Hype Detection
Reject if the content:
- Uses engagement bait language ("game changer", "revolutionary", "RIP X")
- Makes unsubstantiated claims without evidence
- Is primarily promotional without technical substance
- Uses excessive superlatives or emotional manipulation

## Required Output (JSON format)
{{
    "score": <1-10 overall score>,
    "summary": "<2-sentence technical summary of the content>",
    "hype_check": "<1-sentence explaining why this IS or ISN'T signal>",
    "rejection_reason": "<if score < 7, explain why; otherwise null>"
}}

Be strict. Only high-quality technical content should score >= 7.
Respond ONLY with the JSON object, no other text."""

        return prompt

    async def _call_anthropic(self, prompt: str) -> str:
        """Call Anthropic Claude API."""
        # Run sync client in thread pool
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self.client.messages.create(
                model=self.model,
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}]
            )
        )

        return response.content[0].text

    async def _call_openai(self, prompt: str) -> str:
        """Call OpenAI GPT API."""
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self.client.chat.completions.create(
                model=self.model,
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}]
            )
        )

        return response.choices[0].message.content

    def _parse_evaluation(self, response: str) -> Tuple[int, str, str, Optional[str]]:
        """
        Parse LLM evaluation response.

        Returns (score, summary, hype_check, rejection_reason)
        """
        # Default values
        score = 0
        summary = "Unable to generate summary"
        hype_check = "Unable to verify"
        rejection_reason = "Parsing failed"

        try:
            # Try to extract JSON from response
            json_match = re.search(r'\{[^{}]*\}', response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())

                score = int(data.get("score", 0))
                summary = data.get("summary", summary)
                hype_check = data.get("hype_check", hype_check)
                rejection_reason = data.get("rejection_reason")

                # Clamp score
                score = max(1, min(10, score))

        except json.JSONDecodeError as e:
            self.logger.warning("json_parse_failed", error=str(e), response=response[:200])
        except Exception as e:
            self.logger.warning("parse_evaluation_failed", error=str(e))

        return score, summary, hype_check, rejection_reason

    async def validate_claim(self, item: ContentItem) -> bool:
        """
        Validate claims in content by checking linked resources.

        For items claiming "breakthroughs" or major advances, verify
        that supporting evidence (code, paper, benchmarks) exists.
        """
        if not self.enable_validation:
            return True

        # Keywords that indicate claims needing validation
        claim_keywords = [
            "breakthrough", "state-of-the-art", "sota", "outperforms",
            "beats", "faster than", "x faster", "revolutionary",
            "first ever", "novel", "new approach"
        ]

        text = f"{item.title} {item.description}".lower()
        has_claim = any(kw in text for kw in claim_keywords)

        if not has_claim:
            return True  # No extraordinary claims

        # Check for supporting evidence
        has_evidence = item.has_github_link or item.has_paper_link

        if not has_evidence:
            self.logger.info(
                "claim_validation_failed",
                item_id=item.id,
                reason="no_supporting_evidence"
            )
            return False

        return True


async def test_filter():
    """Test the HypeSlayer filter."""
    from config import load_config
    from scrapers.base import ContentItem, ContentSource
    from datetime import datetime, timezone

    config = load_config()
    filter_engine = HypeSlayer(config)

    # Create test items
    test_items = [
        ContentItem(
            id="test_1",
            source=ContentSource.HACKER_NEWS,
            title="NumPy 2.0 Released with SIMD Optimizations",
            url="https://numpy.org/news/",
            description="NumPy 2.0 includes significant performance improvements through SIMD vectorization. Benchmarks show 2-3x speedup on numerical operations.",
            engagement_score=500,
            comment_count=200,
            has_github_link=True,
        ),
        ContentItem(
            id="test_2",
            source=ContentSource.TWITTER,
            title="AI will change everything!!!",
            url="https://twitter.com/example",
            description="This new AI tool will 10x your productivity and revolutionize how you work. Don't miss out!",
            engagement_score=1000,
            comment_count=50,
        ),
        ContentItem(
            id="test_3",
            source=ContentSource.GITHUB,
            title="[Python] astropy/astropy",
            url="https://github.com/astropy/astropy",
            description="Astronomy and astrophysics core library. New release includes improved FITS handling and WCS transformations.",
            engagement_score=4000,
            comment_count=100,
            has_github_link=True,
        ),
    ]

    results = await filter_engine.filter_items(test_items)

    print(f"Filtered {len(test_items)} items, {len(results)} passed")
    for result in results:
        print(f"\n{'='*60}")
        print(f"Title: {result.item.title}")
        print(f"Score: {result.score}/10")
        print(f"Summary: {result.summary}")
        print(f"Hype Check: {result.hype_check}")


if __name__ == "__main__":
    asyncio.run(test_filter())

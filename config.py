"""
Configuration module for Signal-to-Noise Curator.
Loads settings from environment variables with sensible defaults.
"""

import os
from pathlib import Path
from typing import List, Optional
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Load .env file
load_dotenv()


class LLMConfig(BaseModel):
    """LLM provider configuration."""
    provider: str = Field(default="anthropic")
    anthropic_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_model: str = "claude-sonnet-4-20250514"
    openai_model: str = "gpt-4o"


class GoogleConfig(BaseModel):
    """Google Docs configuration."""
    doc_id: str
    credentials_path: Path = Path("credentials.json")
    use_oauth: bool = False


class HackerNewsConfig(BaseModel):
    """Hacker News scraper configuration."""
    min_score: int = 50
    min_comments: int = 10
    max_items: int = 50


class GitHubConfig(BaseModel):
    """GitHub Trending scraper configuration."""
    languages: List[str] = ["python", "rust", "go"]
    since: str = "daily"  # daily, weekly, monthly
    max_items: int = 30


class TwitterConfig(BaseModel):
    """Twitter/X scraper configuration."""
    firecrawl_api_key: Optional[str] = None
    accounts: List[str] = []
    nitter_instance: str = "https://nitter.privacydev.net"
    max_items: int = 30


class FilterConfig(BaseModel):
    """Filtering engine configuration."""
    min_score_threshold: int = 7
    enable_claim_validation: bool = True
    max_content_age_hours: int = 48


class Config(BaseModel):
    """Main configuration class."""
    llm: LLMConfig
    google: GoogleConfig
    hackernews: HackerNewsConfig
    github: GitHubConfig
    twitter: TwitterConfig
    filter: FilterConfig

    # General settings
    dry_run: bool = False
    verbose: bool = False
    log_level: str = "INFO"
    api_call_delay: float = 1.0
    max_concurrent_requests: int = 5


# User interests for relevance scoring
INTERESTS: List[str] = [
    # Core research areas
    "astrophysics",
    "stellar physics",
    "computational astrophysics",
    "numerical simulation",

    # High-performance computing
    "high-performance computing",
    "HPC",
    "parallel computing",
    "MPI",
    "OpenMP",
    "GPU computing",
    "CUDA",

    # Programming languages
    "Python optimization",
    "NumPy",
    "SciPy",
    "Numba",
    "Cython",
    "Fortran",
    "modern Fortran",

    # AI/ML architectures
    "transformer architecture",
    "attention mechanism",
    "model architecture",
    "neural network",
    "deep learning",
    "machine learning",
    "LLM architecture",
    "mixture of experts",
    "model quantization",
    "model compression",

    # Local LLM deployment
    "local LLM",
    "llama.cpp",
    "ollama",
    "vLLM",
    "GGUF",
    "model serving",
    "inference optimization",
    "edge AI",
    "on-device AI",

    # DevOps/Infrastructure
    "Docker",
    "containerization",
    "Kubernetes",
    "CI/CD",
    "MLOps",

    # Music technology
    "audio synthesis",
    "digital signal processing",
    "DSP",
    "audio plugin",
    "VST",
    "MIDI",
    "synthesizer",
    "audio programming",
    "real-time audio",
    "JUCE",
    "SuperCollider",
]

# Hype phrases that indicate low-signal content
HYPE_PHRASES: List[str] = [
    # Absolutist claims
    "will change everything",
    "changes everything",
    "changed everything",
    "revolutionize",
    "revolutionary",
    "game changer",
    "game-changer",
    "paradigm shift",

    # Death/replacement claims
    "RIP",
    "is dead",
    "is dying",
    "kills",
    "killer",
    "end of",
    "death of",

    # Productivity hype
    "10x",
    "100x",
    "1000x",
    "boost your productivity",
    "change your life",
    "transform your",
    "unlock your potential",

    # Engagement bait
    "you won't believe",
    "mind blown",
    "mind-blowing",
    "insane",
    "crazy",
    "unbelievable",
    "shocking",
    "jaw-dropping",

    # Fear/urgency
    "before it's too late",
    "don't miss",
    "last chance",
    "limited time",
    "act now",
    "you're missing out",
    "FOMO",

    # Vague superlatives
    "the best",
    "the ultimate",
    "the only",
    "the secret",
    "the truth about",
    "what they don't want you to know",

    # Thread/list bait
    "thread",
    "🧵",
    "a thread",
    "here's why",
    "here are",
    "top 10",
    "top 5",

    # Self-promotion patterns
    "I just",
    "just launched",
    "just released",
    "check out my",
    "please RT",
    "please share",
]

# Validation sources that indicate credibility
CREDIBILITY_INDICATORS: List[str] = [
    "github.com",
    "arxiv.org",
    "openreview.net",
    "proceedings.",
    "journal.",
    "acm.org",
    "ieee.org",
    "nature.com",
    "science.org",
    "aps.org",  # American Physical Society
    "aas.org",  # American Astronomical Society
    "blog post",
    "technical blog",
    "documentation",
    "benchmark",
    "reproducible",
    "source code",
    "repository",
]


def load_config() -> Config:
    """Load configuration from environment variables."""

    # Parse list values from env
    twitter_accounts = os.getenv("TWITTER_ACCOUNTS", "")
    twitter_accounts_list = [a.strip() for a in twitter_accounts.split(",") if a.strip()]

    github_languages = os.getenv("GITHUB_LANGUAGES", "python,rust,go")
    github_languages_list = [l.strip() for l in github_languages.split(",") if l.strip()]

    return Config(
        llm=LLMConfig(
            provider=os.getenv("LLM_PROVIDER", "anthropic"),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY"),
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o"),
        ),
        google=GoogleConfig(
            doc_id=os.getenv("GOOGLE_DOC_ID", ""),
            credentials_path=Path(os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")),
            use_oauth=os.getenv("USE_GOOGLE_OAUTH", "false").lower() == "true",
        ),
        hackernews=HackerNewsConfig(
            min_score=int(os.getenv("HN_MIN_SCORE", "50")),
            min_comments=int(os.getenv("HN_MIN_COMMENTS", "10")),
            max_items=int(os.getenv("MAX_ITEMS_PER_SOURCE", "50")),
        ),
        github=GitHubConfig(
            languages=github_languages_list,
            since=os.getenv("GITHUB_SINCE", "daily"),
            max_items=int(os.getenv("MAX_ITEMS_PER_SOURCE", "50")),
        ),
        twitter=TwitterConfig(
            firecrawl_api_key=os.getenv("FIRECRAWL_API_KEY"),
            accounts=twitter_accounts_list,
            nitter_instance=os.getenv("NITTER_INSTANCE", "https://nitter.privacydev.net"),
            max_items=int(os.getenv("MAX_ITEMS_PER_SOURCE", "50")),
        ),
        filter=FilterConfig(
            min_score_threshold=int(os.getenv("MIN_SCORE_THRESHOLD", "7")),
            enable_claim_validation=os.getenv("ENABLE_CLAIM_VALIDATION", "true").lower() == "true",
            max_content_age_hours=int(os.getenv("MAX_CONTENT_AGE_HOURS", "48")),
        ),
        dry_run=os.getenv("DRY_RUN", "false").lower() == "true",
        verbose=os.getenv("VERBOSE", "false").lower() == "true",
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        api_call_delay=float(os.getenv("API_CALL_DELAY", "1.0")),
        max_concurrent_requests=int(os.getenv("MAX_CONCURRENT_REQUESTS", "5")),
    )

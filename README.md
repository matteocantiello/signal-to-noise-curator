# Signal-to-Noise Curator

A daily tech/AI news aggregator that filters for high-signal content using LLM-powered analysis. Built for researchers who want substance over hype.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         SIGNAL-TO-NOISE CURATOR                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │                        DATA SOURCES (Scrapers)                        │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────────┐   │   │
│  │  │ Hacker News │  │   GitHub    │  │    Twitter/X (via RSS/     │   │   │
│  │  │ (Algolia)   │  │  Trending   │  │    Nitter/Firecrawl)       │   │   │
│  │  └──────┬──────┘  └──────┬──────┘  └─────────────┬───────────────┘   │   │
│  └─────────┼────────────────┼───────────────────────┼───────────────────┘   │
│            │                │                       │                        │
│            └────────────────┼───────────────────────┘                        │
│                             ▼                                                │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │                    FILTERING ENGINE ("Hype-Slayer")                   │   │
│  │                                                                        │   │
│  │  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────┐   │   │
│  │  │ Interest Match  │  │ Hype Detection  │  │ Claim Validation    │   │   │
│  │  │ (Astrophysics,  │  │ (Engagement     │  │ (GitHub/Paper/Blog  │   │   │
│  │  │  HPC, AI, DSP)  │  │  Bait Filter)   │  │  Link Required)     │   │   │
│  │  └────────┬────────┘  └────────┬────────┘  └──────────┬──────────┘   │   │
│  │           │                    │                      │               │   │
│  │           └────────────────────┼──────────────────────┘               │   │
│  │                                ▼                                       │   │
│  │                    ┌─────────────────────┐                            │   │
│  │                    │   LLM Scoring &     │                            │   │
│  │                    │   Summary Gen       │                            │   │
│  │                    │   (Anthropic API)   │                            │   │
│  │                    └──────────┬──────────┘                            │   │
│  │                               │                                        │   │
│  │                    Score ≥ 7? ─┼─ Yes ──▶ Keep                        │   │
│  │                               └─ No  ──▶ Discard                      │   │
│  └───────────────────────────────┼──────────────────────────────────────┘   │
│                                  ▼                                           │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │                         OUTPUT (Writer)                               │   │
│  │                    ┌─────────────────────┐                            │   │
│  │                    │   Google Docs API   │                            │   │
│  │                    │   Daily Digest      │                            │   │
│  │                    └─────────────────────┘                            │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘

                         AUTOMATION OPTIONS
┌─────────────────────────────────────────────────────────────────────────────┐
│  GitHub Actions (Recommended)  │  Cron Job (VPS)  │  AWS Lambda/GCP Cloud   │
│  - Free for public repos       │  - Full control  │  - Serverless scaling   │
│  - Easy secrets management     │  - Persistent    │  - Pay per execution    │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Features

- **Multi-Source Aggregation**: Hacker News, GitHub Trending, Twitter/X
- **LLM-Powered Filtering**: Uses Claude/GPT to evaluate technical depth
- **Hype Detection**: Automatically filters engagement bait language
- **Claim Validation**: Verifies "breakthroughs" have supporting evidence
- **Interest Matching**: Tailored for astrophysics, HPC, AI, Docker, music tech
- **Google Docs Output**: Clean daily digest with hyperlinks and summaries

## Prerequisites

- Python 3.10+
- Google Cloud Project with Docs API enabled
- Anthropic API key (or OpenAI)
- (Optional) Firecrawl API key for Twitter scraping

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/signal-to-noise-curator.git
cd signal-to-noise-curator

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env

# Edit .env with your API keys
```

## Google Cloud Setup

### 1. Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (e.g., "signal-to-noise-curator")
3. Note your Project ID

### 2. Enable Google Docs API

1. In Cloud Console, go to **APIs & Services > Library**
2. Search for "Google Docs API"
3. Click **Enable**
4. Also enable "Google Drive API" (needed for file access)

### 3. Create Service Account Credentials

1. Go to **APIs & Services > Credentials**
2. Click **Create Credentials > Service Account**
3. Name: `curator-service-account`
4. Role: **Editor** (or create custom role with Docs/Drive permissions)
5. Click **Done**

### 4. Generate Key File

1. Click on the created service account
2. Go to **Keys** tab
3. **Add Key > Create new key > JSON**
4. Save as `credentials.json` in project root

### 5. Share Your Google Doc

1. Create a new Google Doc for the digest
2. Copy the Document ID from the URL:
   `https://docs.google.com/document/d/{DOCUMENT_ID}/edit`
3. Share the doc with your service account email:
   `curator-service-account@your-project.iam.gserviceaccount.com`
4. Give **Editor** permission

### 6. Alternative: OAuth 2.0 (for personal use)

If you prefer user-based auth instead of service account:

```bash
# This will open browser for OAuth consent
python -c "from writers.google_docs import GoogleDocsWriter; GoogleDocsWriter(use_oauth=True)"
```

## Configuration

Edit `.env` with your settings:

```bash
# Required
ANTHROPIC_API_KEY=sk-ant-xxxxx
GOOGLE_DOC_ID=your-document-id

# Optional (defaults shown)
GOOGLE_CREDENTIALS_PATH=credentials.json
MIN_SCORE_THRESHOLD=7
MAX_ITEMS_PER_SOURCE=50
LLM_PROVIDER=anthropic  # or 'openai'

# For Twitter/X scraping (optional)
FIRECRAWL_API_KEY=fc-xxxxx
TWITTER_ACCOUNTS=kaboraminski,ylecun,AndrewYNg

# OpenAI (if using instead of Anthropic)
OPENAI_API_KEY=sk-xxxxx
```

## Usage

### Run Manually

```bash
# Full pipeline
python main.py

# Dry run (no Google Docs write)
python main.py --dry-run

# Verbose output
python main.py --verbose

# Only specific sources
python main.py --sources hackernews,github
```

### Run with Docker

```bash
docker build -t signal-curator .
docker run --env-file .env -v $(pwd)/credentials.json:/app/credentials.json signal-curator
```

## Automation Setup

### Option 1: GitHub Actions (Recommended)

The workflow is already configured in `.github/workflows/daily_digest.yml`.

1. Go to your repo **Settings > Secrets and variables > Actions**
2. Add these secrets:
   - `ANTHROPIC_API_KEY`
   - `GOOGLE_DOC_ID`
   - `GOOGLE_CREDENTIALS_JSON` (paste entire JSON content)
   - (Optional) `FIRECRAWL_API_KEY`

3. The action runs daily at 7 AM UTC by default.

### Option 2: Cron Job (VPS)

```bash
# Edit crontab
crontab -e

# Add line to run at 7 AM daily
0 7 * * * cd /path/to/signal-to-noise-curator && /path/to/venv/bin/python main.py >> /var/log/curator.log 2>&1
```

### Option 3: AWS Lambda

See `deployment/aws_lambda/` for Lambda-compatible handler.

## Customization

### Adding Interest Topics

Edit `config.py`:

```python
INTERESTS = [
    "high-performance computing",
    "Python optimization",
    "Fortran",
    "AI model architectures",
    "transformer models",
    "local LLM deployment",
    "Docker containers",
    "music synthesis",
    "DSP algorithms",
    "astrophysics simulation",
    # Add your topics here
]
```

### Adding Hype Phrases to Block

```python
HYPE_PHRASES = [
    "AI will change everything",
    "RIP",
    "10x your life",
    "game changer",
    "you won't believe",
    # Add patterns here
]
```

### Adding Twitter Accounts to Monitor

Edit `.env`:
```bash
TWITTER_ACCOUNTS=account1,account2,account3
```

## Output Format

Each digest entry looks like:

```
═══════════════════════════════════════════════════════════════
📅 Daily Tech Digest - January 26, 2026
═══════════════════════════════════════════════════════════════

▸ Optimizing NumPy with SIMD: A Deep Dive (Score: 9/10)
  https://example.com/numpy-simd

  Summary: New approach to vectorizing NumPy operations using AVX-512
  instructions shows 3.2x speedup on numerical workloads. Includes
  benchmarks against standard NumPy and Numba implementations.

  Hype Check: ✓ Includes reproducible benchmarks, GitHub repo with
  full source code, and detailed methodology section.

───────────────────────────────────────────────────────────────
```

## Troubleshooting

### "Quota exceeded" errors
- Google Docs API has rate limits; the tool includes automatic backoff

### "Permission denied" on Google Doc
- Ensure service account email has Editor access to the document

### Empty results
- Check if your interest topics are too narrow
- Lower `MIN_SCORE_THRESHOLD` temporarily to debug

### Twitter scraping fails
- Twitter/X changes frequently; check Firecrawl/Nitter status
- RSS bridges may need updating

## License

MIT License - See LICENSE file

## Contributing

PRs welcome! Please ensure:
- Code follows existing style
- New scrapers implement `BaseScraper` interface
- Tests pass before submitting

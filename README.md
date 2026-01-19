# ORCID to bluesky

This script fetches publications from a list of ORCIDs and posts them to bluesky.

## Installation

Install dependencies:

```bash
pip install -r requirements.txt
```

## Configuration

Create a `config.yaml` file with your ORCID IDs and settings:

```yaml
orcid_ids:
  - 0000-0000-0000-0001
  - 0000-0000-0000-0002

days_back: 7
max_posts_total: 5

hashtags:
  - "#OpenScience"
  - "#Research"
```

Set environment variables for Bluesky authentication:

```bash
export BLUESKY_HANDLE="your.handle.bsky.social"
export BLUESKY_APP_PASSWORD="your-app-password"
```

## Usage

Run the script:

```bash
python orcid_to_bluesky.py
```

## Testing

Run the test suite:

```bash
python -m unittest test_orcid_to_bluesky.py
```

Or run with verbose output:

```bash
python -m unittest test_orcid_to_bluesky.py -v
```

Run specific test classes:

```bash
python -m unittest test_orcid_to_bluesky.TestFetchOrcidName
```

Run a specific test:

```bash
python -m unittest test_orcid_to_bluesky.TestFetchOrcidName.test_fetch_orcid_name_success
```

## Features

- Fetches recent publications from multiple ORCID profiles
- Identifies all configured authors on each paper
- Posts to Bluesky with author links, DOI, and hashtags
- Automatically truncates long titles to stay within character limits
- Deduplicates papers to avoid posting the same work multiple times


import os
import time
import yaml
import requests
from datetime import datetime, timedelta, timezone
from atproto import Client, client_utils

ORCID_API_BASE = "https://pub.orcid.org/v3.0"
MAX_CHARS = 300


def load_config():
    print("Loading config.yaml")
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    print("Loaded config:", cfg)
    return cfg


def fetch_orcid_name(orcid_id: str) -> str:
    """
    Fetch the display name for an ORCID id from the public ORCID API.
    Falls back to the ORCID id string if anything goes wrong.
    """
    url = f"{ORCID_API_BASE}/{orcid_id}/person"
    headers = {"Accept": "application/vnd.orcid+json"}
    print(f"Requesting ORCID person record for {orcid_id}: {url}")

    try:
        r = requests.get(url, headers=headers, timeout=30)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"  Failed to fetch name for {orcid_id}: {e}")
        return orcid_id

    name = data.get("name", {}) or {}
    given = (name.get("given-names", {}) or {}).get("value") or ""
    family = (name.get("family-name", {}) or {}).get("value") or ""

    full_name = " ".join(part for part in [given, family] if part).strip()
    if not full_name:
        full_name = orcid_id

    print(f"  Resolved {orcid_id} to name: {full_name}")
    return full_name


def fetch_works(orcid_id: str):
    url = f"{ORCID_API_BASE}/{orcid_id}/works"
    headers = {"Accept": "application/vnd.orcid+json"}
    print(f"Requesting ORCID works for {orcid_id}: {url}")
    try:
        r = requests.get(url, headers=headers, timeout=30)
        r.raise_for_status()
        data = r.json()
        groups = data.get("group", []) or []
        print(f"  Retrieved {len(groups)} groups for {orcid_id}")
    except Exception as e:
        print(f"  Failed to fetch works for {orcid_id}: {e}")
        groups = []
    return groups


def fetch_work_detail(orcid_id: str, put_code: str):
    """Fetch full work detail including all contributors."""
    url = f"{ORCID_API_BASE}/{orcid_id}/work/{put_code}"
    headers = {"Accept": "application/vnd.orcid+json"}
    try:
        r = requests.get(url, headers=headers, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"  Failed to fetch work detail {put_code}: {e}")
        return None


def extract_contributor_orcids(work_detail):
    """Extract ORCID IDs from work contributors."""
    orcids = []
    if not work_detail:
        return orcids
    contributors = work_detail.get("contributors", {}).get("contributor", []) or []
    for contrib in contributors:
        orcid_obj = contrib.get("contributor-orcid") or {}
        orcid_path = orcid_obj.get("path")
        if orcid_path:
            orcids.append(orcid_path)
    return orcids


def filter_recent(groups, days: int, orcid_id: str):
    """
    Keep works whose CREATED date is within the last `days`.
    Fall back to last-modified-date only if created-date is missing.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    print(f"  Filtering works with created-date >= {cutoff.isoformat()}")
    results = []

    for g in groups:
        for ws in g.get("work-summary", []) or []:
            created_ts = ws.get("created-date", {}).get("value")
            modified_ts = ws.get("last-modified-date", {}).get("value")

            ts_to_use = created_ts or modified_ts
            if not ts_to_use:
                continue

            dt = datetime.fromtimestamp(int(ts_to_use) / 1000, tz=timezone.utc)
            if dt < cutoff:
                continue

            # Title
            title_obj = ws.get("title", {}) or {}
            tval = title_obj.get("title", {}) or {}
            if isinstance(tval, dict):
                title = tval.get("value", "(no title)")
            elif isinstance(tval, str):
                title = tval
            else:
                title = "(no title)"

            # Try DOI
            url = None
            for ext in ws.get("external-ids", {}).get("external-id", []) or []:
                if (ext.get("external-id-type") or "").lower() == "doi":
                    val = ext.get("external-id-value")
                    if val:
                        url = "https://doi.org/" + val
                        break

            results.append(
                {
                    "title": title,
                    "url": url,
                    "date": dt,
                    "put_code": ws.get("put-code"),
                    "source_orcid": orcid_id,
                }
            )

    print(f"  Found {len(results)} works after filtering by created-date")
    # newest first by created-date
    return sorted(results, key=lambda x: x["date"], reverse=True)


def build_post_builder(
    author_names: list[tuple[str, str]],
    title: str,
    doi_url: str | None,
    hashtags: list[str],
):
    """
    Build a Bluesky post with links and tags, truncating the title if needed
    to stay within MAX_CHARS characters.
    author_names: list of (name, orcid_url) tuples
    """

    def make_builder(current_title: str):
        b = client_utils.TextBuilder()

        # Name line, with ORCID links for all authors
        b.text("New paper from ")
        for i, (name, url) in enumerate(author_names):
            if i > 0:
                if i == len(author_names) - 1:
                    b.text(" and ")
                else:
                    b.text(", ")
            b.link(name, url)

        # Title
        b.text("\n" + current_title)

        # DOI line
        if doi_url:
            b.text("\n")
            b.link(doi_url, doi_url)

        # Hashtags line
        if hashtags:
            b.text("\n")
            for i, tag in enumerate(hashtags):
                clean = tag.lstrip("#")
                visible = "#" + clean
                if i < len(hashtags) - 1:
                    visible += " "
                b.tag(visible, clean)

        return b

    # First try with full title
    builder = make_builder(title)
    text = builder.build_text()
    if len(text) <= MAX_CHARS:
        return builder

    # If too long, compute how much room we have for the title
    overhead = len(text) - len(title)  # everything except the title
    allowed = MAX_CHARS - overhead - 1  # minus 1 for ellipsis

    if allowed <= 0:
        allowed = 1

    short = title[:allowed]
    # Avoid cutting in the middle of a word if possible
    if " " in short:
        short = short.rsplit(" ", 1)[0]
    short = short + "…"

    builder = make_builder(short)
    text2 = builder.build_text()
    print(f"  Truncated title, final length {len(text2)} characters")
    return builder


def main():
    cfg = load_config()

    handle = os.getenv("BLUESKY_HANDLE")
    app_pw = os.getenv("BLUESKY_APP_PASSWORD")
    if not handle or not app_pw:
        raise RuntimeError("BLUESKY_HANDLE or BLUESKY_APP_PASSWORD not set")

    hashtags = cfg.get("hashtags", [])
    print("Using hashtags:", hashtags)

    print("Logging in to Bluesky as", handle)
    client = Client()
    client.login(handle, app_pw)

    max_posts = int(cfg.get("max_posts_total", 5))
    posted = 0

    # Cache ORCID → name within a single run
    name_cache: dict[str, str] = {}
    
    # Track posted works by DOI to avoid duplicates
    posted_dois: set[str] = set()
    
    # Collect all works from all authors first
    all_works = []
    for oid in cfg["orcid_ids"]:
        print(f"\n=== Checking {oid} ===")
        groups = fetch_works(oid)
        items = filter_recent(groups, int(cfg["days_back"]), oid)
        all_works.extend(items)
        print(f"  Found {len(items)} recent works")
    
    # Sort all works by date (newest first) and remove duplicates by put_code
    seen_put_codes = set()
    unique_works = []
    for work in sorted(all_works, key=lambda x: x["date"], reverse=True):
        # Use put_code + source_orcid as unique identifier
        work_id = f"{work['source_orcid']}:{work['put_code']}"
        if work_id not in seen_put_codes:
            seen_put_codes.add(work_id)
            unique_works.append(work)
    
    print(f"\n=== Processing {len(unique_works)} unique works ===")
    
    for item in unique_works:
        if posted >= max_posts:
            break
        
        # Skip if we already posted this DOI
        if item["url"] and item["url"] in posted_dois:
            print(f"  Skipping duplicate DOI: {item['url']}")
            continue
        
        # Fetch full work detail to get all contributors
        work_detail = fetch_work_detail(item["source_orcid"], item["put_code"])
        if not work_detail:
            print(f"  Skipping work {item['put_code']} (failed to fetch details)")
            continue
        
        # Find which config authors are on this paper
        paper_orcids = extract_contributor_orcids(work_detail)
        matching_authors = []
        
        for config_orcid in cfg["orcid_ids"]:
            if config_orcid in paper_orcids:
                if config_orcid not in name_cache:
                    name_cache[config_orcid] = fetch_orcid_name(config_orcid)
                matching_authors.append((
                    name_cache[config_orcid],
                    f"https://orcid.org/{config_orcid}"
                ))
        
        if not matching_authors:
            print(f"  Skipping work (no config authors found on paper)")
            continue
        
        print(f"  Found {len(matching_authors)} matching authors: {[a[0] for a in matching_authors]}")
        
        builder = build_post_builder(
            author_names=matching_authors,
            title=item["title"],
            doi_url=item["url"],
            hashtags=hashtags,
        )

        text_preview = builder.build_text()
        print(
            "  Posting (preview):",
            text_preview.replace("\n", " | "),
            f"({len(text_preview)} chars)",
        )

        client.send_post(builder)
        
        if item["url"]:
            posted_dois.add(item["url"])

        posted += 1
        time.sleep(1)

    print(f"\nFinished. Posted {posted} items.")


if __name__ == "__main__":
    main()

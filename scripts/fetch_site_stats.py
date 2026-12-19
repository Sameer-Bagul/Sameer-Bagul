#!/usr/bin/env python3
"""
Fetch live public metrics for the profile README cards into data/site_stats.json:
- GitHub profile counts (public_repos, followers)
- Featured repo stars and forks
- Latest release tag for flowframex-releases
- Blog article count and latest 3 posts from https://www.sameerbagul.com/blog (via JSON-LD)

Preserves the previous data/site_stats.json snapshot on any transient failure so
scheduled CI runs never blank out cards. Omitting timestamps avoids noisy daily diffs
when no metric changed.
"""
import html
import json
import os
import re
import sys

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
OUT = os.path.join(ROOT, "data", "site_stats.json")
USERNAME = os.environ.get("GH_PROFILE_USER", "Sameer-Bagul")
BLOG_URL = os.environ.get("BLOG_URL", "https://www.sameerbagul.com/blog")

TRACKED_REPOS = [
    "NoteForge-AI",
    "athena-end-to-end-ai-agent",
    "jalsakhi-ai-powered-precision-agriculture-platform",
    "flowframex-releases",
    "create-e2e-saas",
    "Wcareer",
]

DEFAULT_STATS = {
    "github": {
        "public_repos": 0,
        "followers": 0,
    },
    "repos": {},
    "flowframex_version": "",
    "blog": {
        "total_posts": 0,
        "latest": [],
    },
}


def load_existing():
    if not os.path.exists(OUT):
        return json.loads(json.dumps(DEFAULT_STATS))
    try:
        with open(OUT, encoding="utf-8") as fh:
            data = json.load(fh)
        merged = json.loads(json.dumps(DEFAULT_STATS))
        if isinstance(data.get("github"), dict):
            merged["github"].update(data["github"])
        if isinstance(data.get("repos"), dict):
            merged["repos"].update(data["repos"])
        if isinstance(data.get("flowframex_version"), str):
            merged["flowframex_version"] = data["flowframex_version"]
        if isinstance(data.get("blog"), dict):
            merged["blog"].update(data["blog"])
        return merged
    except Exception as e:
        print(f"warning: could not read existing {OUT}: {e}", file=sys.stderr)
        return json.loads(json.dumps(DEFAULT_STATS))


def gh_headers():
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-readme-cards",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_github_stats(stats, headers):
    try:
        r = requests.get(f"https://api.github.com/users/{USERNAME}", headers=headers, timeout=12)
        if r.ok:
            payload = r.json()
            stats["github"] = {
                "public_repos": int(payload.get("public_repos", stats["github"]["public_repos"])),
                "followers": int(payload.get("followers", stats["github"]["followers"])),
            }
        else:
            print(f"warning: GitHub user API returned HTTP {r.status_code}", file=sys.stderr)
    except Exception as e:
        print(f"warning: GitHub user API failed: {e}", file=sys.stderr)

    for slug in TRACKED_REPOS:
        try:
            r = requests.get(f"https://api.github.com/repos/{USERNAME}/{slug}", headers=headers, timeout=12)
            if r.ok:
                payload = r.json()
                stats["repos"][slug] = {
                    "stars": int(payload.get("stargazers_count", 0)),
                    "forks": int(payload.get("forks_count", 0)),
                }
            else:
                print(f"warning: repo {slug} API returned HTTP {r.status_code}", file=sys.stderr)
        except Exception as e:
            print(f"warning: repo {slug} API failed: {e}", file=sys.stderr)

    try:
        r = requests.get(
            f"https://api.github.com/repos/{USERNAME}/flowframex-releases/releases/latest",
            headers=headers,
            timeout=12,
        )
        if r.ok:
            tag = str(r.json().get("tag_name") or "").strip()
            if tag:
                stats["flowframex_version"] = tag
        else:
            print(f"warning: flowframex latest release returned HTTP {r.status_code}", file=sys.stderr)
    except Exception as e:
        print(f"warning: flowframex latest release failed: {e}", file=sys.stderr)


def parse_blog_html(body):
    """Extract total post count and latest posts from JSON-LD + card anchor metadata."""
    meta_by_path = {}
    for m in re.finditer(r'<a[^>]+href="(/blog/[^"#?]+)"[^>]*>(.*?)</a>', body, re.S):
        path = m.group(1).rstrip("/")
        text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
        mm = re.match(
            r"^([A-Za-z0-9 &/-]+?)\s+(\d+\s*min\s*read)\s*[•·]\s*([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4})",
            text,
        )
        if mm:
            meta_by_path[path] = {
                "category": mm.group(1).strip(),
                "read_time": mm.group(2).strip(),
                "date": mm.group(3).strip(),
            }

    total_posts = 0
    latest = []
    for blk in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', body, re.S):
        try:
            data = json.loads(blk)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict) or data.get("@type") != "CollectionPage":
            continue
        main = data.get("mainEntity") or {}
        if main.get("@type") != "ItemList":
            continue
        items = main.get("itemListElement") or []
        total_posts = int(main.get("numberOfItems") or len(items))
        for item in items[:3]:
            url = str(item.get("url") or "").strip()
            title = html.unescape(str(item.get("name") or "")).strip()
            if not url or not title:
                continue
            path_m = re.search(r"(/blog/[^#?]+)", url)
            meta = meta_by_path.get(path_m.group(1).rstrip("/") if path_m else "", {})
            latest.append(
                {
                    "title": title,
                    "url": url,
                    "category": meta.get("category", "Article"),
                    "read_time": meta.get("read_time", ""),
                    "date": meta.get("date", ""),
                }
            )
        break

    if not latest and meta_by_path:
        total_posts = total_posts or len(meta_by_path)
    return total_posts, latest


def fetch_blog_stats(stats):
    try:
        r = requests.get(BLOG_URL, headers={"User-Agent": f"{USERNAME}-readme-cards"}, timeout=15)
        if not r.ok:
            print(f"warning: blog returned HTTP {r.status_code}", file=sys.stderr)
            return
        total_posts, latest = parse_blog_html(r.text)
        if total_posts > 0 and latest:
            stats["blog"] = {"total_posts": total_posts, "latest": latest}
        else:
            print("warning: could not parse blog JSON-LD items; keeping existing snapshot", file=sys.stderr)
    except Exception as e:
        print(f"warning: blog fetch failed: {e}", file=sys.stderr)


def main():
    stats = load_existing()
    fetch_github_stats(stats, gh_headers())
    fetch_blog_stats(stats)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    print(
        f"wrote data/site_stats.json "
        f"(repos={stats['github']['public_repos']}, followers={stats['github']['followers']}, "
        f"flowframex={stats['flowframex_version'] or '-'}, blog_posts={stats['blog']['total_posts']})"
    )


if __name__ == "__main__":
    main()

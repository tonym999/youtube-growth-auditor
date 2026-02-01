#!/usr/bin/env python3
"""
YouTube Channel Growth Auditor
===============================
Analyses a YouTube channel's publicly available metrics to determine
whether its growth appears organic or suspicious.

Usage:
    python youtube_growth_auditor.py --channel-id <CHANNEL_ID> --api-key <YOUR_API_KEY>
    python youtube_growth_auditor.py --channel @handle --api-key <YOUR_API_KEY>

    You can also set the env var YOUTUBE_API_KEY instead of passing --api-key.

Getting a free API key:
    1. Go to https://console.cloud.google.com/
    2. Create a project (or select an existing one)
    3. Enable the "YouTube Data API v3"
    4. Go to Credentials -> Create Credentials -> API Key

Finding a channel ID:
    - Go to the channel page on YouTube
    - The URL will be youtube.com/channel/<CHANNEL_ID>
    - Or use youtube.com/@handle and view page source for the canonical channel ID
    - Or simply use --channel @handle with this tool

Requirements:
    pip install -r requirements.txt
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from functools import wraps

try:
    import requests
except ImportError:
    print("ERROR: 'requests' package required. Install with: pip install requests")
    sys.exit(1)

try:
    from tabulate import tabulate
except ImportError:
    tabulate = None  # We'll fall back to manual formatting


# ─── Configuration ───────────────────────────────────────────────────────────

BASE_URL = "https://www.googleapis.com/youtube/v3"

# Thresholds for flagging suspicious patterns
THRESHOLDS = {
    "min_views_per_sub_ratio": 0.02,        # Avg views per video / subscribers
    "min_like_to_view_ratio": 0.005,        # Likes / views (0.5%)
    "min_comment_to_view_ratio": 0.0005,    # Comments / views (0.05%)
    "max_views_coefficient_of_variation": 3.0,  # View count volatility across videos
    "min_engagement_rate": 0.01,            # (likes + comments) / views (1%)
    "suspicious_sub_spike_multiplier": 5.0, # Not directly measurable via API but noted
}

# ANSI color codes (with fallback for non-TTY)
class Colors:
    """ANSI color codes with automatic fallback for non-TTY environments."""
    
    def __init__(self):
        self.enabled = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    
    @property
    def RED(self):
        return "\033[91m" if self.enabled else ""
    
    @property
    def YELLOW(self):
        return "\033[93m" if self.enabled else ""
    
    @property
    def GREEN(self):
        return "\033[92m" if self.enabled else ""
    
    @property
    def CYAN(self):
        return "\033[96m" if self.enabled else ""
    
    @property
    def BOLD(self):
        return "\033[1m" if self.enabled else ""
    
    @property
    def RESET(self):
        return "\033[0m" if self.enabled else ""

COLORS = Colors()


# ─── Retry Decorator ─────────────────────────────────────────────────────────

def retry_with_backoff(max_retries: int = 3, base_delay: float = 1.0):
    """Decorator that retries a function with exponential backoff on failure."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except requests.exceptions.RequestException as e:
                    last_exception = e
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)
                        print(f"  {COLORS.YELLOW}Request failed, retrying in {delay:.1f}s...{COLORS.RESET}")
                        time.sleep(delay)
            raise last_exception
        return wrapper
    return decorator


# ─── API Helpers ─────────────────────────────────────────────────────────────

@retry_with_backoff(max_retries=3, base_delay=1.0)
def api_get(endpoint: str, params: dict, api_key: str) -> dict:
    """Make a GET request to the YouTube Data API with retry logic."""
    params["key"] = api_key
    url = f"{BASE_URL}/{endpoint}"
    resp = requests.get(url, params=params, timeout=30)
    
    if resp.status_code == 403:
        error_detail = resp.json().get("error", {}).get("message", resp.text)
        if "quota" in error_detail.lower():
            print(f"{COLORS.RED}ERROR: API quota exceeded. Try again tomorrow or use a different API key.{COLORS.RESET}")
        else:
            print(f"{COLORS.RED}API Error (403): {error_detail}{COLORS.RESET}")
        sys.exit(1)
    
    if resp.status_code != 200:
        error_detail = resp.json().get("error", {}).get("message", resp.text)
        print(f"{COLORS.RED}API Error ({resp.status_code}): {error_detail}{COLORS.RESET}")
        sys.exit(1)
    
    return resp.json()


def resolve_channel_handle(handle: str, api_key: str) -> str:
    """Resolve a YouTube handle (@username) to a channel ID."""
    # Remove @ prefix if present
    handle = handle.lstrip("@")
    
    # Use the search API to find the channel
    data = api_get("search", {
        "part": "snippet",
        "q": f"@{handle}",
        "type": "channel",
        "maxResults": 1,
    }, api_key)
    
    items = data.get("items", [])
    if not items:
        print(f"{COLORS.RED}ERROR: Could not find channel with handle '@{handle}'{COLORS.RESET}")
        sys.exit(1)
    
    channel_id = items[0]["snippet"]["channelId"]
    channel_title = items[0]["snippet"]["title"]
    print(f"  Resolved @{handle} -> {channel_title} ({channel_id})")
    
    return channel_id


def get_channel_info(channel_id: str, api_key: str) -> dict:
    """Fetch channel-level statistics and metadata."""
    data = api_get("channels", {
        "part": "snippet,statistics,contentDetails",
        "id": channel_id,
    }, api_key)

    items = data.get("items", [])
    if not items:
        print(f"{COLORS.RED}ERROR: No channel found with ID '{channel_id}'{COLORS.RESET}")
        sys.exit(1)

    return items[0]


def get_recent_videos(uploads_playlist_id: str, api_key: str, max_videos: int = 50, quiet: bool = False) -> list:
    """Fetch the most recent video IDs from the channel's uploads playlist."""
    video_ids = []
    page_token = None
    total_fetched = 0

    while len(video_ids) < max_videos:
        params = {
            "part": "contentDetails",
            "playlistId": uploads_playlist_id,
            "maxResults": min(50, max_videos - len(video_ids)),
        }
        if page_token:
            params["pageToken"] = page_token

        data = api_get("playlistItems", params, api_key)
        for item in data.get("items", []):
            video_ids.append(item["contentDetails"]["videoId"])

        total_fetched = len(video_ids)
        if not quiet:
            print(f"\r  Fetched {total_fetched} video IDs...", end="", flush=True)

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    if not quiet:
        print()  # New line after progress
    
    return video_ids


def get_video_details(video_ids: list, api_key: str, quiet: bool = False) -> list:
    """Fetch statistics for a batch of video IDs (max 50 per request)."""
    videos = []
    total_batches = (len(video_ids) + 49) // 50
    
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        batch_num = (i // 50) + 1
        
        if not quiet:
            print(f"\r  Fetching video details... batch {batch_num}/{total_batches}", end="", flush=True)
        
        data = api_get("videos", {
            "part": "snippet,statistics,contentDetails",
            "id": ",".join(batch),
        }, api_key)
        videos.extend(data.get("items", []))
    
    if not quiet:
        print()  # New line after progress
    
    return videos


# ─── Analysis Functions ──────────────────────────────────────────────────────

def safe_int(val, default=0):
    """Safely convert a value to int."""
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def analyse_channel(channel_info: dict, videos: list) -> dict:
    """Run all analyses and return a structured report."""
    stats = channel_info["statistics"]
    snippet = channel_info["snippet"]

    total_subs = safe_int(stats.get("subscriberCount"))
    total_views = safe_int(stats.get("viewCount"))
    total_videos = safe_int(stats.get("videoCount"))
    channel_created = snippet.get("publishedAt", "Unknown")

    # ── Per-video metrics ─────────────────────────────────────────────────
    video_metrics = []
    for v in videos:
        vs = v.get("statistics", {})
        vsnip = v.get("snippet", {})
        views = safe_int(vs.get("viewCount"))
        likes = safe_int(vs.get("likeCount"))
        comments = safe_int(vs.get("commentCount"))
        title = vsnip.get("title", "Unknown")
        published = vsnip.get("publishedAt", "")

        engagement = (likes + comments) / views if views > 0 else 0
        like_ratio = likes / views if views > 0 else 0
        comment_ratio = comments / views if views > 0 else 0

        video_metrics.append({
            "title": title[:60],
            "published": published[:10],
            "views": views,
            "likes": likes,
            "comments": comments,
            "engagement_rate": engagement,
            "like_ratio": like_ratio,
            "comment_ratio": comment_ratio,
        })

    # ── Aggregate calculations ────────────────────────────────────────────
    view_counts = [v["views"] for v in video_metrics]
    engagement_rates = [v["engagement_rate"] for v in video_metrics]
    like_ratios = [v["like_ratio"] for v in video_metrics]
    comment_ratios = [v["comment_ratio"] for v in video_metrics]

    avg_views = sum(view_counts) / len(view_counts) if view_counts else 0
    avg_engagement = sum(engagement_rates) / len(engagement_rates) if engagement_rates else 0
    avg_like_ratio = sum(like_ratios) / len(like_ratios) if like_ratios else 0
    avg_comment_ratio = sum(comment_ratios) / len(comment_ratios) if comment_ratios else 0

    # Views-to-subscriber ratio
    views_per_sub = avg_views / total_subs if total_subs > 0 else 0

    # Coefficient of variation for view counts (measures volatility)
    if len(view_counts) > 1 and avg_views > 0:
        variance = sum((v - avg_views) ** 2 for v in view_counts) / len(view_counts)
        std_dev = variance ** 0.5
        cv_views = std_dev / avg_views
    else:
        cv_views = 0

    # ── Red flags ─────────────────────────────────────────────────────────
    flags = []

    if total_subs > 1000 and views_per_sub < THRESHOLDS["min_views_per_sub_ratio"]:
        flags.append({
            "flag": "LOW VIEWS-TO-SUBSCRIBER RATIO",
            "detail": f"Average views per video ({avg_views:,.0f}) is only "
                      f"{views_per_sub:.2%} of subscribers ({total_subs:,}). "
                      f"Organic channels typically see 2-10%+.",
            "severity": "HIGH",
        })

    if avg_like_ratio < THRESHOLDS["min_like_to_view_ratio"] and avg_views > 100:
        flags.append({
            "flag": "LOW LIKE-TO-VIEW RATIO",
            "detail": f"Average like ratio is {avg_like_ratio:.3%}. "
                      f"Organic content typically sees 1-5%+.",
            "severity": "MEDIUM",
        })

    if avg_comment_ratio < THRESHOLDS["min_comment_to_view_ratio"] and avg_views > 100:
        flags.append({
            "flag": "LOW COMMENT-TO-VIEW RATIO",
            "detail": f"Average comment ratio is {avg_comment_ratio:.4%}. "
                      f"Very low commenting can indicate passive/bot viewership.",
            "severity": "MEDIUM",
        })

    if avg_engagement < THRESHOLDS["min_engagement_rate"] and avg_views > 100:
        flags.append({
            "flag": "LOW OVERALL ENGAGEMENT",
            "detail": f"Average engagement rate is {avg_engagement:.3%}. "
                      f"Healthy channels typically see 2-8%+.",
            "severity": "HIGH",
        })

    if cv_views > THRESHOLDS["max_views_coefficient_of_variation"]:
        flags.append({
            "flag": "HIGHLY VOLATILE VIEW COUNTS",
            "detail": f"Coefficient of variation in views is {cv_views:.2f}. "
                      f"Extreme volatility may indicate bought views on specific videos.",
            "severity": "MEDIUM",
        })

    # Check for dead videos (very low views relative to average)
    if avg_views > 0:
        dead_videos = [v for v in video_metrics if v["views"] < avg_views * 0.05]
        if len(dead_videos) > len(video_metrics) * 0.3:
            flags.append({
                "flag": "MANY DEAD VIDEOS",
                "detail": f"{len(dead_videos)} of {len(video_metrics)} recent videos have "
                          f"<5% of the average view count. May indicate a few videos with "
                          f"bought views inflating the average.",
                "severity": "MEDIUM",
            })

    # Check for engagement consistency
    if len(engagement_rates) > 5:
        eng_variance = sum((e - avg_engagement) ** 2 for e in engagement_rates) / len(engagement_rates)
        eng_std = eng_variance ** 0.5
        if avg_engagement > 0:
            eng_cv = eng_std / avg_engagement
            if eng_cv > 2.0:
                flags.append({
                    "flag": "INCONSISTENT ENGAGEMENT",
                    "detail": f"Engagement rate varies wildly across videos (CV={eng_cv:.2f}). "
                              f"Organic audiences tend to engage more consistently.",
                    "severity": "LOW",
                })

    # ── Overall verdict ───────────────────────────────────────────────────
    high_flags = sum(1 for f in flags if f["severity"] == "HIGH")
    med_flags = sum(1 for f in flags if f["severity"] == "MEDIUM")

    if high_flags >= 2:
        verdict = "SUSPICIOUS - Multiple strong indicators of inorganic growth"
    elif high_flags == 1 and med_flags >= 1:
        verdict = "QUESTIONABLE - Some concerning patterns detected"
    elif med_flags >= 2:
        verdict = "SLIGHTLY SUSPICIOUS - Minor anomalies worth investigating"
    elif len(flags) == 0:
        verdict = "LIKELY ORGANIC - No red flags detected in available data"
    else:
        verdict = "MOSTLY CLEAN - Minor concerns but nothing definitive"

    return {
        "channel_name": snippet.get("title", "Unknown"),
        "channel_id": channel_info["id"],
        "created": channel_created[:10],
        "total_subscribers": total_subs,
        "total_views": total_views,
        "total_videos": total_videos,
        "videos_analysed": len(video_metrics),
        "avg_views_per_video": avg_views,
        "views_to_sub_ratio": views_per_sub,
        "avg_engagement_rate": avg_engagement,
        "avg_like_ratio": avg_like_ratio,
        "avg_comment_ratio": avg_comment_ratio,
        "view_count_cv": cv_views,
        "flags": flags,
        "verdict": verdict,
        "video_metrics": video_metrics,
    }


# ─── Output / Reporting ─────────────────────────────────────────────────────

def print_report(report: dict):
    """Print a formatted report to stdout."""
    sep = "=" * 72

    print(f"\n{COLORS.BOLD}{sep}")
    print(f"  YOUTUBE CHANNEL GROWTH AUDIT REPORT")
    print(f"{sep}{COLORS.RESET}\n")

    print(f"  {COLORS.CYAN}Channel:{COLORS.RESET}       {report['channel_name']}")
    print(f"  {COLORS.CYAN}Channel ID:{COLORS.RESET}    {report['channel_id']}")
    print(f"  {COLORS.CYAN}Created:{COLORS.RESET}       {report['created']}")
    print(f"  {COLORS.CYAN}Subscribers:{COLORS.RESET}   {report['total_subscribers']:,}")
    print(f"  {COLORS.CYAN}Total Views:{COLORS.RESET}   {report['total_views']:,}")
    print(f"  {COLORS.CYAN}Total Videos:{COLORS.RESET}  {report['total_videos']:,}")
    print(f"  {COLORS.CYAN}Analysed:{COLORS.RESET}      {report['videos_analysed']} most recent videos")

    print(f"\n{'─' * 72}")
    print(f"  {COLORS.BOLD}KEY METRICS{COLORS.RESET}")
    print(f"{'─' * 72}\n")

    print(f"  Avg views/video:         {report['avg_views_per_video']:>12,.0f}")
    print(f"  Views-to-subscriber %:   {report['views_to_sub_ratio']:>12.2%}")
    print(f"  Avg engagement rate:     {report['avg_engagement_rate']:>12.3%}")
    print(f"  Avg like-to-view ratio:  {report['avg_like_ratio']:>12.3%}")
    print(f"  Avg comment-to-view %:   {report['avg_comment_ratio']:>12.4%}")
    print(f"  View count volatility:   {report['view_count_cv']:>12.2f} (CV)")

    print(f"\n{'─' * 72}")
    print(f"  {COLORS.BOLD}RED FLAGS{COLORS.RESET}")
    print(f"{'─' * 72}\n")

    if report["flags"]:
        for i, f in enumerate(report["flags"], 1):
            if f["severity"] == "HIGH":
                severity_color = COLORS.RED
                severity_icon = "[!!!]"
            elif f["severity"] == "MEDIUM":
                severity_color = COLORS.YELLOW
                severity_icon = "[!!]"
            else:
                severity_color = COLORS.GREEN
                severity_icon = "[!]"
            
            print(f"  {i}. {severity_color}{severity_icon} [{f['severity']}] {f['flag']}{COLORS.RESET}")
            print(f"     {f['detail']}\n")
    else:
        print(f"  {COLORS.GREEN}[OK] No red flags detected.{COLORS.RESET}\n")

    print(f"{'─' * 72}")
    
    # Color the verdict based on outcome
    verdict = report['verdict']
    if "SUSPICIOUS" in verdict or "QUESTIONABLE" in verdict:
        verdict_color = COLORS.RED
    elif "SLIGHTLY" in verdict:
        verdict_color = COLORS.YELLOW
    else:
        verdict_color = COLORS.GREEN
    
    print(f"  {COLORS.BOLD}VERDICT:{COLORS.RESET} {verdict_color}{verdict}{COLORS.RESET}")
    print(f"{'─' * 72}\n")

    # Top/bottom videos by engagement
    sorted_by_eng = sorted(report["video_metrics"], key=lambda x: x["engagement_rate"], reverse=True)

    if sorted_by_eng:
        print(f"  {COLORS.BOLD}TOP 5 VIDEOS BY ENGAGEMENT:{COLORS.RESET}")
        for v in sorted_by_eng[:5]:
            print(f"    {COLORS.GREEN}{v['engagement_rate']:.2%}{COLORS.RESET}  |  {v['views']:>10,} views  |  {v['title']}")

        print(f"\n  {COLORS.BOLD}BOTTOM 5 VIDEOS BY ENGAGEMENT:{COLORS.RESET}")
        for v in sorted_by_eng[-5:]:
            eng_color = COLORS.RED if v['engagement_rate'] < 0.01 else COLORS.YELLOW
            print(f"    {eng_color}{v['engagement_rate']:.2%}{COLORS.RESET}  |  {v['views']:>10,} views  |  {v['title']}")

    print(f"\n{sep}")
    print(f"  {COLORS.CYAN}NOTE:{COLORS.RESET} This analysis uses publicly available metrics only.")
    print(f"  For deeper analysis, cross-reference with SocialBlade history")
    print(f"  and look for subscriber count timeline anomalies.")
    print(f"{sep}\n")


def export_json(report: dict, filepath: str):
    """Export the full report as JSON."""
    with open(filepath, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"  {COLORS.GREEN}JSON report exported to: {filepath}{COLORS.RESET}")


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Audit a YouTube channel's growth for signs of inorganic activity.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python youtube_growth_auditor.py --channel-id UCxxxxxxxxxxxxxxxxxxxxxx --api-key AIzaSy...
  python youtube_growth_auditor.py --channel @MrBeast
  python youtube_growth_auditor.py --channel-id UCxxxxxxxxxxxxxxxxxxxxxx --max-videos 100
  python youtube_growth_auditor.py --channel @handle --export-json report.json --quiet

Environment variables:
  YOUTUBE_API_KEY    Your YouTube Data API v3 key (alternative to --api-key)
        """,
    )
    parser.add_argument("--channel-id", default=None, help="YouTube channel ID (starts with UC...)")
    parser.add_argument("--channel", default=None, help="YouTube handle (e.g., @MrBeast)")
    parser.add_argument("--api-key", default=None, help="YouTube Data API v3 key")
    parser.add_argument("--max-videos", type=int, default=50, help="Number of recent videos to analyse (default: 50)")
    parser.add_argument("--export-json", default=None, help="Path to export JSON report")
    parser.add_argument("--quiet", "-q", action="store_true", help="Suppress progress output (useful for scripting)")

    args = parser.parse_args()

    # Validate channel input
    if not args.channel_id and not args.channel:
        print(f"{COLORS.RED}ERROR: Provide either --channel-id or --channel @handle{COLORS.RESET}")
        sys.exit(1)
    
    if args.channel_id and args.channel:
        print(f"{COLORS.YELLOW}WARNING: Both --channel-id and --channel provided. Using --channel-id.{COLORS.RESET}")

    api_key = args.api_key or os.environ.get("YOUTUBE_API_KEY")
    if not api_key:
        print(f"{COLORS.RED}ERROR: Provide an API key via --api-key or YOUTUBE_API_KEY env var.")
        print(f"       Get a free key at https://console.cloud.google.com/{COLORS.RESET}")
        sys.exit(1)

    # Resolve handle to channel ID if needed
    channel_id = args.channel_id
    if not channel_id and args.channel:
        if not args.quiet:
            print(f"\n  Resolving handle {args.channel}...")
        channel_id = resolve_channel_handle(args.channel, api_key)

    if not args.quiet:
        print(f"\n  Fetching channel info for {channel_id}...")
    channel_info = get_channel_info(channel_id, api_key)

    uploads_playlist = (
        channel_info.get("contentDetails", {})
        .get("relatedPlaylists", {})
        .get("uploads")
    )
    if not uploads_playlist:
        print(f"{COLORS.RED}ERROR: Could not find uploads playlist for this channel.{COLORS.RESET}")
        sys.exit(1)

    if not args.quiet:
        print(f"  Fetching up to {args.max_videos} recent videos...")
    video_ids = get_recent_videos(uploads_playlist, api_key, max_videos=args.max_videos, quiet=args.quiet)
    
    if not args.quiet:
        print(f"  Found {len(video_ids)} videos. Fetching details...")
    videos = get_video_details(video_ids, api_key, quiet=args.quiet)

    if not args.quiet:
        print(f"  Analysing...")
    report = analyse_channel(channel_info, videos)
    
    if not args.quiet:
        print_report(report)

    if args.export_json:
        export_json(report, args.export_json)
        if args.quiet:
            # In quiet mode with JSON export, just print the verdict to stdout
            print(report["verdict"])


if __name__ == "__main__":
    main()

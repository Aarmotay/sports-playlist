import requests
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

API_BASES = (
    "https://api.ppv.st/api",
    "https://api.ppv.tj/api",
    "https://api.ppvs.pk/api",
    "https://api.ppv.rw/api",
    "https://api.ppv.ms/api",
    "https://api.ppv.bi/api",
    "https://api.ppv.ug/api",
    "https://api.ppv.cx/api",
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://ppv.st/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://ppv.st",
}

# Ad domains block list
AD_DOMAINS = [
    "doubleclick", "googlesyndication", "adservice", "analytics",
    "tracking", "pixel", "banner", "popup", "ads.", "/ads/",
    "adserver", "adnetwork", "advertisement",
]
EMBED_HOSTS = {"taifood-blog.asia", "embedindia.st", "embedindia.com", "streamer.st"}
MAX_EMBED_EVENTS = 60
MAX_EMBEDS_PER_EVENT = 2

def is_ad_url(url):
    """Check if URL is an ad"""
    url_lower = url.lower()
    return any(ad in url_lower for ad in AD_DOMAINS)

def get_poster_url(poster):
    """Poster URL fix করো"""
    if not poster:
        return "https://ppv.st/favicon.ico"
    if poster.startswith('http'):
        return poster
    if poster.startswith('/api/'):
        return f"https://ppv.st{poster}"
    return f"https://ppv.st/api/images/proxy/{poster}"

def direct_hls_url(source):
    if not isinstance(source, dict):
        return None
    value = source.get("m3u8")
    source_type = source.get("type") or source.get("source_type")
    if not value and source_type == "playlist":
        value = source.get("data") or source.get("url")
    if (
        isinstance(value, str)
        and value.startswith(("http://", "https://"))
        and ".m3u8" in value.lower()
        and not is_ad_url(value)
    ):
        return value
    return None

def event_sources(event):
    if not isinstance(event, dict):
        return []
    sources = [event]
    for key in ("sources", "substreams"):
        children = event.get(key, [])
        if isinstance(children, list):
            sources.extend(source for source in children if isinstance(source, dict))
    return sources

def extract_hls_sources(event):
    """Return direct HLS URLs exposed on an event or its source entries."""
    hls_sources = []
    seen_urls = set()
    for source in event_sources(event):
        value = direct_hls_url(source)
        if not value or value in seen_urls:
            continue
        seen_urls.add(value)
        label = (
            source.get("source_tag")
            or source.get("name")
            or source.get("tag")
            or source.get("label")
        )
        hls_sources.append((label, value, source.get("referer")))
    return hls_sources

def extract_embed_sources(event):
    """Return EmbedIndia iframe URLs that need runtime resolution."""
    if not isinstance(event, dict):
        return []

    embeds = []
    seen_urls = set()
    for source in event_sources(event):
        if direct_hls_url(source):
            continue
        embed_url = source.get("iframe")
        if not isinstance(embed_url, str) or embed_url in seen_urls:
            continue
        seen_urls.add(embed_url)
        label = (
            source.get("source_tag")
            or source.get("name")
            or source.get("tag")
            or event.get("name")
        )
        embeds.append((label, embed_url))
    return embeds

def resolve_embed(embed_url):
    """Run the pinned EmbedIndia WASM bridge and extract its configured HLS URL."""
    try:
        parsed = urlparse(embed_url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or parsed.hostname not in EMBED_HOSTS:
        print(f"  Skipping unsupported embed host: {parsed.hostname or 'invalid URL'}")
        return None

    match = re.search(r"/embed(?:-noads)?/(?:admin/)?([^?#]+)", parsed.path)
    if not match:
        print("  Skipping embed URL without a recognized player path")
        return None

    resolver_script = Path(
        os.environ.get(
            "PPV_RESOLVER_SCRIPT",
            ".ppv-resolver/src/providers/run_gasm_india.js",
        )
    )
    if not resolver_script.is_file():
        print(f"  Resolver script not found: {resolver_script}")
        return None

    preload = Path(__file__).parent / "ci/ppv_resolver/capture_native_fetch.cjs"
    env = os.environ.copy()
    require_option = f"--require={preload.resolve()}"
    env["NODE_OPTIONS"] = " ".join(
        part for part in (env.get("NODE_OPTIONS", ""), require_option) if part
    )
    referer = f"{parsed.scheme}://{parsed.netloc}/"
    try:
        result = subprocess.run(
            [
                "node",
                str(resolver_script),
                match.group(1),
                referer,
                "EMPTY",
                embed_url,
            ],
            capture_output=True,
            text=True,
            timeout=25,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"  Embed resolver failed: {error}")
        return None

    if result.returncode != 0:
        detail = " ".join(result.stderr.split())[-300:]
        print(f"  Embed resolver exited {result.returncode}: {detail}")
        return None

    match = re.search(r'"file":\s*"(https?://[^"]+\.m3u8[^"]*)"', result.stdout)
    if not match:
        print("  Embed resolver returned no HLS playlist")
        return None
    try:
        hls_url = json.loads(f'"{match.group(1)}"')
    except ValueError:
        print("  Embed resolver returned an invalid HLS URL")
        return None

    if is_ad_url(hls_url):
        return None
    hls_host = urlparse(hls_url).hostname or ""
    stream_referer = (
        "https://embedindia.st/"
        if any(domain in hls_host for domain in ("indianservers.st", "embedindia.st"))
        or "taifood" in parsed.hostname
        else referer
    )
    return hls_url, stream_referer

def is_247_channel(event):
    """Return True for always-on channels and 24/7 streams."""
    if not isinstance(event, dict):
        return True
    if event.get("always_live") in (True, 1, "1"):
        return True
    if event.get("tag") == "24/7 channel":
        return True
    category = str(event.get("category") or "").strip().lower()
    if "24/7" in category:
        return True
    name = str(event.get("name") or "").strip().upper()
    return name.startswith("24/7 ")

def is_live_event(event):
    """Return True only for scheduled live events (not TV channels)."""
    if is_247_channel(event):
        return False
    try:
        return int(event.get("starts_at") or 0) > 0
    except (TypeError, ValueError):
        return False

def is_current_or_soon(event, now):
    if not is_live_event(event):
        return False
    try:
        starts_at = int(event.get("starts_at") or 0)
        ends_at = int(event.get("ends_at") or 0)
    except (TypeError, ValueError):
        return False
    return starts_at <= now + 12 * 60 * 60 and (ends_at == 0 or ends_at >= now - 60 * 60)

def get_matches():
    """Fetch and flatten the provider's category-grouped catalog."""
    errors = []
    for base in API_BASES:
        url = f"{base}/streams"
        try:
            res = requests.get(url, headers=HEADERS, timeout=15)
            res.raise_for_status()
        except requests.RequestException as error:
            errors.append(f"{url}: {error}")
            continue

        try:
            payload = res.json()
        except ValueError:
            content_type = res.headers.get("Content-Type", "unknown")
            body = " ".join(res.text.split())[:160]
            errors.append(
                f"{url}: expected JSON, got HTTP {res.status_code} "
                f"({content_type}); response: {body!r}"
            )
            continue

        if not isinstance(payload, dict) or payload.get("success") is not True:
            errors.append(f"{url}: API response was unsuccessful or malformed")
            continue

        categories = payload.get("streams")
        if not isinstance(categories, list):
            errors.append(f"{url}: response did not contain a streams list")
            continue

        matches = []
        for category in categories:
            if not isinstance(category, dict):
                continue
            category_name = category.get("category", "sports")
            events = category.get("streams", [])
            if not isinstance(events, list):
                continue
            for event in events:
                if isinstance(event, dict):
                    matches.append({
                        **event,
                        "category": event.get("category_name") or category_name,
                    })
        return matches

    raise RuntimeError("Unable to fetch PPV catalog: " + " | ".join(errors))

def generate_playlist():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    playlist = f"""#EXTM3U
#PLAYLIST: PPV Sports Live
# Auto-generated: {now}
# Source: ppv.st
# Ad-free playlist

"""
    seen_urls = set()
    total_channels = 0
    total_matches = 0

    print(f"🚀 Starting playlist generation at {now}")
    print("=" * 50)

    all_matches = get_matches()
    print(f"📺 Catalog: {len(all_matches)} events found")
    if not all_matches:
        raise RuntimeError("PPV catalog was empty; leaving playlist.m3u unchanged")

    # Duplicate remove
    seen_ids = set()
    unique_matches = []
    for m in all_matches:
        mid = m.get('id', '')
        if mid and mid not in seen_ids:
            seen_ids.add(mid)
            unique_matches.append(m)

    # Keep only scheduled live events. Drop 24/7 channels and always-on TV
    # channels such as NFL Network, CNN and the 24/7 show streams.
    unique_matches = [match for match in unique_matches if is_live_event(match)]

    print(f"\n📊 Total live events: {len(unique_matches)}")
    print("=" * 50)
    print("Resolving playable streams...")
    now_epoch = int(time.time())
    resolver_events = [
        match for match in unique_matches if is_current_or_soon(match, now_epoch)
    ]
    resolver_events.sort(key=lambda event: int(event.get("starts_at") or 0))
    resolver_events = resolver_events[:MAX_EMBED_EVENTS]
    print(
        f"Attempting EmbedIndia resolution for up to {len(resolver_events)} "
        f"current/upcoming events"
    )

    resolver_event_ids = {match.get("id") for match in resolver_events}
    for match in unique_matches:
        title = match.get("name", "Live Match")
        category = match.get("category", "sports").upper()
        poster = get_poster_url(match.get("poster", ""))
        hls_sources = extract_hls_sources(match)
        if match.get("id") in resolver_event_ids:
            embeds = extract_embed_sources(match)[:MAX_EMBEDS_PER_EVENT]
            for label, embed_url in embeds:
                print(f"  Resolving {title} [{label or 'Main'}]")
                resolved = resolve_embed(embed_url)
                if resolved:
                    hls_url, referer = resolved
                    hls_sources.append((label, hls_url, referer))

        for label, hls_url, referer in hls_sources:
            if hls_url in seen_urls:
                continue

            seen_urls.add(hls_url)
            channel_name = f"{title} [{label}]" if label and len(hls_sources) > 1 else title
            playlist += (
                f'#EXTINF:-1 tvg-logo="{poster}" group-title="{category}", {channel_name}\n'
                f'#EXTVLCOPT:http-user-agent={HEADERS["User-Agent"]}\n'
                f'#EXTVLCOPT:http-referrer={referer or HEADERS["Referer"]}\n'
                f"{hls_url}\n\n"
            )
            total_channels += 1

        if hls_sources:
            total_matches += 1

    if total_channels == 0:
        raise RuntimeError(
            "No live event streams were resolved; leaving playlist.m3u unchanged"
        )

    # Save playlist
    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(playlist)

    print("\n" + "=" * 50)
    print(f"✅ DONE!")
    print(f"   Matches: {total_matches}")
    print(f"   Channels: {total_channels}")
    print(f"   Saved: playlist.m3u")
    print("=" * 50)

    return total_channels

if __name__ == "__main__":
    generate_playlist()

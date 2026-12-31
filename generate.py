import requests
from datetime import datetime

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

def extract_hls_sources(event):
    """Return direct HLS URLs exposed on an event or its source entries."""
    if not isinstance(event, dict):
        return []

    candidates = [(event.get("name"), event.get("m3u8"), event.get("referer"))]
    for key in ("sources", "substreams"):
        sources = event.get(key, [])
        if not isinstance(sources, list):
            continue
        for source in sources:
            if not isinstance(source, dict):
                continue
            value = source.get("m3u8")
            source_type = source.get("type") or source.get("source_type")
            if not value and source_type == "playlist":
                value = source.get("data") or source.get("url")
            label = (
                source.get("name")
                or source.get("source_tag")
                or source.get("tag")
                or source.get("label")
            )
            candidates.append((label, value, source.get("referer")))

    hls_sources = []
    seen_urls = set()
    for label, value, referer in candidates:
        if (
            not isinstance(value, str)
            or not value.startswith(("http://", "https://"))
            or ".m3u8" not in value.lower()
            or is_ad_url(value)
            or value in seen_urls
        ):
            continue
        seen_urls.add(value)
        hls_sources.append((label, value, referer))

    return hls_sources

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
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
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

    print(f"\n📊 Total unique matches: {len(unique_matches)}")
    print("=" * 50)
    print("Fetching streams...")

    for match in unique_matches:
        title = match.get("name", "Live Match")
        category = match.get("category", "sports").upper()
        poster = get_poster_url(match.get("poster", ""))
        hls_sources = extract_hls_sources(match)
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
            "PPV catalog contains no direct HLS URLs (only embed sources); "
            "leaving playlist.m3u unchanged"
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

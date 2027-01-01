import requests
import base64
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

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
SPORTSBITE_API = "https://sportsbite.org/api/schedule"
SPORTSBITE_REFERER = "https://sportsbite.org/"
SPORTSBITE_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Referer": SPORTSBITE_REFERER,
    "Origin": "https://sportsbite.org",
    "Accept": "application/json, text/plain, */*",
}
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

def resolve_sportsbite_stream(embed_url):
    """Decode a SportsBite selfhost embed into its master HLS URL."""
    try:
        parsed = urlparse(embed_url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or "/selfhost/" not in parsed.path:
        print("  Skipping unsupported SportsBite embed URL")
        return None

    raw_url = embed_url + ("&" if "?" in embed_url else "?") + "raw=1"
    headers = {
        "User-Agent": HEADERS["User-Agent"],
        "Referer": SPORTSBITE_REFERER,
        "Accept": "text/html,*/*",
    }
    try:
        res = requests.get(raw_url, headers=headers, timeout=20, allow_redirects=True)
    except requests.RequestException as error:
        print(f"  SportsBite embed error: {error}")
        return None
    if res.status_code != 200:
        print(f"  SportsBite embed HTTP {res.status_code}")
        return None

    match = re.search(r'atob\(\s*["\']([^"\']+)["\']\s*\)', res.text or "")
    if not match:
        print("  SportsBite embed had no atob path")
        return None
    try:
        path = base64.b64decode(match.group(1)).decode("utf-8").strip()
    except (ValueError, UnicodeDecodeError):
        print("  SportsBite embed path was not valid base64")
        return None
    if not path.startswith("http") and not path.startswith("/"):
        path = "/" + path

    hls_url = urljoin(f"{parsed.scheme}://{parsed.netloc}/", path)
    if is_ad_url(hls_url):
        return None
    return hls_url

def get_sportsbite_matches():
    """Fetch SportsBite live events with selfhost player embeds."""
    matches = []
    page = 1
    while page <= 5:
        try:
            res = requests.get(
                SPORTSBITE_API,
                params={"status": "live", "limit": 100, "page": page},
                headers=SPORTSBITE_HEADERS,
                timeout=15,
            )
            res.raise_for_status()
            payload = res.json()
        except (requests.RequestException, ValueError) as error:
            print(f"  SportsBite catalog error: {error}")
            break

        events = payload.get("events") if isinstance(payload, dict) else None
        if not isinstance(events, list):
            break

        for event in events:
            if not isinstance(event, dict):
                continue
            streams = []
            for stream in event.get("streams") or []:
                if not isinstance(stream, dict):
                    continue
                embed_url = stream.get("embed_url") or ""
                if not embed_url.startswith(("http://", "https://")):
                    continue
                if "/selfhost/" not in urlparse(embed_url).path:
                    continue
                label = stream.get("name") or stream.get("quality") or "SportsBite"
                streams.append((label, embed_url))
            if not streams:
                continue

            teams = event.get("teams") or {}
            home = teams.get("home") or {}
            tournament = event.get("tournament") or {}
            poster = home.get("logo") or tournament.get("logo") or "https://sportsbite.org/favicon.ico"
            matches.append({
                "id": f"sb_{event.get('id') or event.get('slug')}",
                "_source": "sportsbite",
                "name": event.get("title") or "Live Event",
                "category": event.get("sport") or "sports",
                "poster": poster,
                "starts_at": int((event.get("timestamp") or 0) // 1000),
                "ends_at": 0,
                "always_live": False,
                "_sportsbite_streams": streams,
            })

        pagination = payload.get("pagination") or {}
        if page >= int(pagination.get("pages") or 1):
            break
        page += 1

    return matches

def fetch_hls_playlist(url, referer):
    """Fetch one HLS playlist and return raw details for diagnostics."""
    parsed = urlparse(referer or "")
    headers = {
        "User-Agent": HEADERS["User-Agent"],
        "Accept": "*/*",
        "Referer": referer or "https://embedindia.st/",
        "Origin": f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else "https://embedindia.st",
    }
    info = {
        "request_url": url,
        "final_url": None,
        "status": None,
        "content_type": None,
        "server": None,
        "bytes": 0,
        "elapsed_ms": None,
        "has_extm3u": False,
        "line_count": 0,
        "body_preview": "",
        "error": None,
    }
    started = time.time()
    try:
        res = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
        info["elapsed_ms"] = int((time.time() - started) * 1000)
        info["status"] = res.status_code
        info["final_url"] = res.url
        info["content_type"] = res.headers.get("Content-Type")
        info["server"] = res.headers.get("Server")
        info["bytes"] = len(res.content)
        text = res.text or ""
        info["has_extm3u"] = text.lstrip().startswith("#EXTM3U")
        info["line_count"] = sum(
            1 for line in text.splitlines() if line.strip() and not line.strip().startswith("#")
        )
        info["body_preview"] = " ".join(text.split())[:240]
        info["_text"] = text
    except requests.RequestException as error:
        info["elapsed_ms"] = int((time.time() - started) * 1000)
        info["error"] = f"{type(error).__name__}: {error}"
    return info

def check_hls_stream(url, referer):
    """Validate an HLS URL: master playlist plus its first child playlist."""
    master = fetch_hls_playlist(url, referer)
    result = {"master": master, "variant": None, "valid": False, "reason": None}
    if master["error"]:
        result["reason"] = f"request failed: {master['error']}"
    elif master["status"] != 200:
        result["reason"] = f"HTTP {master['status']}"
    elif not master["has_extm3u"]:
        result["reason"] = "response is not an #EXTM3U playlist"
    elif master["line_count"] == 0:
        result["reason"] = "playlist has no variant or segment lines"
    else:
        text = master.get("_text", "")
        if "#EXT-X-STREAM-INF" in text:
            first_line = next(
                line.strip()
                for line in text.splitlines()
                if line.strip() and not line.strip().startswith("#")
            )
            variant_url = urljoin(master["final_url"] or url, first_line)
            variant = fetch_hls_playlist(variant_url, referer)
            result["variant"] = variant
            if variant["error"]:
                result["reason"] = f"variant request failed: {variant['error']}"
            elif variant["status"] != 200:
                result["reason"] = f"variant HTTP {variant['status']}"
            elif not variant["has_extm3u"]:
                result["reason"] = "variant response is not an #EXTM3U playlist"
            elif variant["line_count"] == 0:
                result["reason"] = "variant playlist has no segment lines"
            else:
                result["valid"] = True
        else:
            result["valid"] = True
    master.pop("_text", None)
    if result["variant"]:
        result["variant"].pop("_text", None)
    return result

def log_hls_check(title, label, result):
    """Print detailed HLS diagnostics for one stream."""
    tag = f"{title} [{label or 'Main'}]"
    master = result["master"]
    print(f"  [HLS-TEST] {'PASS' if result['valid'] else 'FAIL'} {tag}")
    print(
        "    master: status={} bytes={} time={}ms type={} server={} extm3u={} lines={}".format(
            master["status"], master["bytes"], master["elapsed_ms"],
            master["content_type"], master["server"], master["has_extm3u"], master["line_count"],
        )
    )
    print(f"    url: {master['request_url']}")
    if master["final_url"] and master["final_url"] != master["request_url"]:
        print(f"    final: {master['final_url']}")
    if master["error"]:
        print(f"    error: {master['error']}")
    if master["body_preview"]:
        print(f"    body: {master['body_preview']!r}")
    variant = result.get("variant")
    if variant:
        print(
            "    variant: status={} bytes={} time={}ms type={} extm3u={} lines={}".format(
                variant["status"], variant["bytes"], variant["elapsed_ms"],
                variant["content_type"], variant["has_extm3u"], variant["line_count"],
            )
        )
        print(f"    variant url: {variant['request_url']}")
        if variant["error"]:
            print(f"    variant error: {variant['error']}")
        if variant["body_preview"]:
            print(f"    variant body: {variant['body_preview']!r}")
    if not result["valid"]:
        print(f"    reason: {result['reason']}")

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
# Sources: ppv.st, sportsbite.org
# Ad-free playlist

"""
    seen_urls = set()
    total_channels = 0
    total_matches = 0
    total_checks = 0
    failed_checks = 0
    validate_hls = os.environ.get("PPV_VALIDATE_HLS", "1") != "0"

    print(f"🚀 Starting playlist generation at {now}")
    print("=" * 50)

    all_matches = get_matches()
    sportsbite_matches = get_sportsbite_matches()
    print(f"📺 Catalog: {len(all_matches)} PPV events, {len(sportsbite_matches)} SportsBite live events")
    all_matches = all_matches + sportsbite_matches
    if not all_matches:
        raise RuntimeError("Catalogs were empty; leaving playlist.m3u unchanged")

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
        f"Attempting stream resolution for up to {len(resolver_events)} "
        f"current/upcoming events"
    )

    resolver_event_ids = {match.get("id") for match in resolver_events}
    for match in unique_matches:
        title = match.get("name", "Live Match")
        category = match.get("category", "sports").upper()
        poster = get_poster_url(match.get("poster", ""))
        hls_sources = extract_hls_sources(match)
        if match.get("_source") == "sportsbite":
            for label, embed_url in match.get("_sportsbite_streams") or []:
                print(f"  Resolving {title} [{label}]")
                hls_url = resolve_sportsbite_stream(embed_url)
                if hls_url:
                    hls_sources.append((label, hls_url, SPORTSBITE_REFERER))
        elif match.get("id") in resolver_event_ids:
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
            if validate_hls:
                check = check_hls_stream(hls_url, referer or HEADERS["Referer"])
                log_hls_check(title, label, check)
                total_checks += 1
                if not check["valid"]:
                    failed_checks += 1
                    continue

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
            "No playable live event streams were found "
            f"({total_checks} HLS checks, {failed_checks} failed); "
            "leaving playlist.m3u unchanged"
        )

    # Save playlist
    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(playlist)

    print("\n" + "=" * 50)
    print(f"✅ DONE!")
    print(f"   Matches: {total_matches}")
    print(f"   Channels: {total_channels}")
    print(f"   HLS checks: {total_checks} ({failed_checks} failed)")
    print(f"   Saved: playlist.m3u")
    print("=" * 50)

    return total_channels

if __name__ == "__main__":
    generate_playlist()

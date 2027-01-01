# 🏆 PPV Sports Live Playlist

Auto-updated sports M3U playlist from ppv.st and SportsBite

## 📺 Playlist URL

```
https://raw.githubusercontent.com/Aarmotay/sports-playlist/main/playlist.m3u
```

## ✨ Features

- 📺 Live events loaded from the PPV catalog API and the SportsBite API
- 🚫 24/7 channels and always-on TV channels are excluded
- 🎯 Current/upcoming embed events are resolved through PPV's EmbedIndia player flow
- 🏟️ SportsBite live events use the master HLS link from the selfhost embed (atob path decoded)
- 🔗 Direct HLS URLs are written to the playlist for IPTV playback testing
- 🚫 Ad-free streams only
- 🔄 Auto-updates every 30 minutes
- 📱 Works with any IPTV player

The workflow extracts expiring HLS URLs from current/upcoming event embeds every 30 minutes. It does not proxy or rewrite media segments; playback compatibility depends on the IPTV player's support for the upstream stream format and headers.

## 🏅 Sports Categories

- Cricket
- Football
- Basketball
- Tennis
- Hockey
- Baseball
- Motor Sports
- Fight (UFC, Boxing)
- Rugby
- Golf

## 🔧 Manual Update

Run locally:
```bash
pip install requests
python generate.py
```

The generator needs Node.js and the pinned resolver files that the GitHub Actions
workflow downloads into `.ppv-resolver`. Copy the "Download pinned PPV
EmbedIndia resolver" step from `.github/workflows/main.yml` before the local run.

## ⏱️ Update Schedule

Playlist updates automatically every **30 minutes** via GitHub Actions.

Last update time is shown inside the playlist file.

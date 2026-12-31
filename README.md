# 🏆 PPV Sports Live Playlist

Auto-updated sports M3U playlist from ppv.st

## 📺 Playlist URL

```
https://raw.githubusercontent.com/YOUR_USERNAME/YOUR_REPO/main/playlist.m3u
```

## ✨ Features

- 📺 Events loaded from the PPV catalog API
- 🎯 Current/upcoming embed events are resolved through PPV's EmbedIndia player flow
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

## ⏱️ Update Schedule

Playlist updates automatically every **30 minutes** via GitHub Actions.

Last update time is shown inside the playlist file.

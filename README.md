# 🏆 PPV Sports Live Playlist

Auto-updated sports M3U playlist from ppv.st

## 📺 Playlist URL

```
https://raw.githubusercontent.com/YOUR_USERNAME/YOUR_REPO/main/playlist.m3u
```

## ✨ Features

- 📺 Events loaded from the PPV catalog API
- 🎯 Only direct HLS URLs are included; embed-only sources are skipped
- 🚫 Ad-free streams only
- 🔄 Auto-updates every 30 minutes
- 📱 Works with any IPTV player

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

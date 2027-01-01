# 🏆 Sports Live Playlist

Auto-updated sports M3U playlist from SportsBite

## 📺 Playlist URL

```
https://raw.githubusercontent.com/Aarmotay/sports-playlist/main/playlist.m3u
```

## ✨ Features

- 📺 Live events loaded from the SportsBite API
- 🚫 24/7 channels and always-on TV channels are excluded
- 🏟️ SportsBite live events use the master HLS link from the selfhost embed (atob path decoded)
- 🔁 Streams that answer 503 "channel warming" are checked again before they are dropped
- 🔗 Direct HLS URLs are written to the playlist for IPTV playback testing
- 🚫 Ad-free streams only
- 🔄 Auto-updates every 30 minutes
- 📱 Works with any IPTV player

The workflow resolves HLS URLs every 30 minutes. It does not proxy or rewrite media segments; playback compatibility depends on the IPTV player's support for the upstream stream format and headers.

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

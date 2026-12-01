#!/usr/bin/env bash
# Fit the rain-window cutaway, burn the listening captions, and mix the two stems.
set -eu
cd "$(dirname "$0")/.."
check_memory() {
  free -m
  free -m | awk '/^Mem:/{exit !($7 >= 5000)}'
}
check_memory
ffmpeg -nostdin -hide_banner -loglevel error -y -i design/episode/assets/episode.wav -i output/foley.wav \
  -filter_complex '[0:a]aresample=48000[voice];[voice][1:a]amix=inputs=2:normalize=0:weights=1 0.90,alimiter=limit=0.95:level=0:latency=1[a]' \
  -map '[a]' -ar 48000 -ac 2 -c:a pcm_s24le output/episode.wav
check_memory
ffmpeg -nostdin -hide_banner -loglevel error -y -i output/foley_picture.mp4 -i assets/window_rain.mp4 \
  -filter_complex_threads 3 \
  -filter_complex "[1:v]fps=60,scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080:(iw-ow)/2:ih-oh,setsar=1,trim=duration=5,split=2[intro][replay];[intro]trim=duration=3.25,setpts=PTS-STARTPTS[open];[replay]setpts=PTS-STARTPTS+73/TB[window];[0:v][open]overlay=0:0:eof_action=pass:enable='lt(t,3.25)'[scene];[scene][window]overlay=0:0:eof_action=pass:enable='gte(t,73)*lt(t,78)',ass=design/opening.ass,subtitles=delivery/foley.srt:force_style='FontName=Noto Sans CJK SC,FontSize=13,PrimaryColour=&H00FFFFFF,OutlineColour=&H0019272B,Outline=1.1,Shadow=0,MarginV=10'[picture]" \
  -map '[picture]' -an -c:v libx264 -threads 5 -preset fast -crf 16 -pix_fmt yuv420p \
  -colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart output/picture.mp4

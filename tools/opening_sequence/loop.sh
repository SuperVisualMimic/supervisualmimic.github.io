#!/bin/sh
# Run from the site root after pack.py. Play all 368 rendered frames at 25 Hz,
# hold the finished GPU for a second and dissolve into the first frame.
set -eu
encode_loop() {
    width=$1
    output=$2
    ffmpeg -nostdin -y -v error -framerate 25/4 -i 'media/opening-wide-%d.webp' \
      -loop 1 -framerate 25 -i media/opening-wide-first.webp \
      -filter_complex "
        [0:v]untile=2x2,scale=$width:-2:flags=lanczos,setsar=1,settb=1/25,format=yuv420p,tpad=stop_mode=clone:stop=37[anim];
        [1:v]scale=$width:-2:flags=lanczos,setsar=1,settb=1/25,format=yuv420p[start];
        [anim][start]xfade=transition=fade:duration=0.48:offset=15.72,format=yuv420p[loop]" \
      -map '[loop]' -t 16.2 -an -c:v libx264 -crf 20 -preset slow -g 50 -movflags +faststart "$output"
}
encode_loop 1440 media/opening-loop.mp4
encode_loop 768 media/opening-loop-small.mp4

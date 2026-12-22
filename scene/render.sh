#!/bin/bash
# Renders both camera views of the boarding scene to scene/out/gate.mp4 and scene/out/door.mp4.
#
#   scene/render.sh              the whole scene (about 2 hours)
#   FROM=450 TO=495 OUT=/some/folder scene/render.sh      only pictures 450 to 494 of each view
#   SCENE=second scene/render.sh  the second scene, to scene/out-second (under an hour)
#
# Safe to stop at any time (Ctrl-C) and start again: finished pictures and stretches are kept. Pictures are deleted
# only after their stretch has been encoded and checked. Stops by itself when free disk space falls below MIN_FREE_GB.
set -euo pipefail
export LC_ALL=C

HERE=$(cd "$(dirname "$0")" && pwd)
BLENDER=${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}
SCENE=${SCENE:-}
export SCENE
MOMENTS=moments${SCENE:+_$SCENE}
OUT=${OUT:-$HERE/out${SCENE:+-$SCENE}}
WORK=${WORK:-$HERE/frames.nosync}
MIN_FREE_GB=${MIN_FREE_GB:-3}
CHUNK=${CHUNK:-150}
FPS=15
FROM=${FROM:-0}
TO=${TO:-$(cd "$HERE" && python3 -B -c 'import '"$MOMENTS"' as m; print(int(m.DURATION * m.FPS))')}

# A changed scene gets its own folder, so old and new pictures are never mixed.
VERSION=$(cat "$HERE"/{$MOMENTS,build_scene,airport,people,bags}.py | shasum | cut -c1-8)
RUN=$WORK/render-$VERSION
mkdir -p "$RUN" "$OUT"

if [ -f "$WORK/render.pid" ] && kill -0 "$(cat "$WORK/render.pid")" 2>/dev/null; then
    echo "Already rendering (process $(cat "$WORK/render.pid"))." >&2
    exit 1
fi
echo $$ > "$WORK/render.pid"
child=
trap 'rm -f "$WORK/render.pid"' EXIT
trap '[ -n "$child" ] && kill "$child" 2>/dev/null; echo "Stopped. Run it again to continue."; exit 130' INT TERM

check_disk() {
    local free
    free=$(df -k "$WORK" | awk 'NR == 2 { print $4 }')
    if awk -v free="$free" -v min="$MIN_FREE_GB" 'BEGIN { exit !(free < min * 1048576) }'; then
        awk -v free="$free" -v min="$MIN_FREE_GB" \
            'BEGIN { printf "Only %.1f GB free, below the %s GB limit. Nothing is lost: free some space and run it again.\n", free / 1048576, min }' >&2
        exit 3
    fi
}

pictures_in() {   # how many pictures a video holds, counted by decoding it
    ffprobe -v error -count_frames -select_streams v -show_entries stream=nb_read_frames -of csv=p=0 "$1"
}

for view in gate door; do
    for ((first = FROM; first < TO; first += CHUNK)); do
        last=$((first + CHUNK < TO ? first + CHUNK : TO))
        count=$((last - first))
        part=$(printf '%s/%s-%05d-%05d.mp4' "$RUN" "$view" "$first" "$last")
        [ -f "$part" ] && continue
        check_disk
        pictures=${part%.mp4}
        log=$RUN/blender.log
        "$BLENDER" -b --factory-startup --python-exit-code 1 --python "$HERE/build_scene.py" -- \
            render "$view" "$first" "$last" "$pictures" > "$log" 2>&1 < /dev/null &
        child=$!
        wait "$child" || { echo "Blender failed, see $log" >&2; exit 1; }
        child=
        grep '^LOG.*rendered' "$log"
        ffmpeg -nostdin -y -v error -framerate $FPS -start_number "$first" -i "$pictures/%05d.jpg" -frames:v "$count" \
            -vf 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p' \
            -c:v libx264 -preset slow -crf 17 -bf 0 -g 30 -video_track_timescale 15360 \
            -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv "$part.tmp.mp4"
        [ "$(pictures_in "$part.tmp.mp4")" = "$count" ] || { echo "$part did not encode completely" >&2; exit 1; }
        mv "$part.tmp.mp4" "$part"
        rm -r "$pictures"
    done
done

for view in gate door; do
    : > "$RUN/$view.txt"
    for ((first = FROM; first < TO; first += CHUNK)); do
        last=$((first + CHUNK < TO ? first + CHUNK : TO))
        printf "file '%s-%05d-%05d.mp4'\n" "$view" "$first" "$last" >> "$RUN/$view.txt"
    done
    ffmpeg -nostdin -y -v error -f concat -i "$RUN/$view.txt" -c copy -video_track_timescale 15360 -movflags +faststart "$RUN/$view.mp4"
    [ "$(pictures_in "$RUN/$view.mp4")" = "$((TO - FROM))" ] || { echo "$view.mp4 is incomplete" >&2; exit 1; }
done
mv "$RUN/gate.mp4" "$OUT/gate.mp4"
mv "$RUN/door.mp4" "$OUT/door.mp4"
echo "Done: $OUT/gate.mp4 and $OUT/door.mp4, $((TO - FROM)) pictures each."

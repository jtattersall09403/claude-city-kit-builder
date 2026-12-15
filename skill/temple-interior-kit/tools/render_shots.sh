#!/bin/sh
# Render every line of a shots file ("name|viewer query") with the interior viewer (PNG; convert to JPEG to commit).
#   render_shots.sh <viewer dir> <shots.txt> <out dir> [width height]
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
VIEWER=$(cd "$1" && pwd); SHOTS=$(realpath "$2"); OUT=$(mkdir -p "$3" && cd "$3" && pwd)
W=${4:-1400}; H=${5:-900}; PORT=8766
python3 -m http.server $PORT -d "$VIEWER" >/dev/null 2>&1 &
SRV=$!; trap 'kill $SRV 2>/dev/null' EXIT; sleep 1
grep -v '^#' "$SHOTS" | grep '|' | xargs -P 4 -I{} sh -c \
  'n=$(echo "{}" | cut -d"|" -f1); q=$(echo "{}" | cut -d"|" -f2); node "'$HERE'/shot.js" "'$OUT'/$n.png" "$q" '$W' '$H' '$PORT

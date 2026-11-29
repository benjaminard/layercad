#!/usr/bin/env bash
# Copy things the installed package needs but that live elsewhere in the repo:
#   app/dist  -> engine/src/layercad/ui        (the built app, served by `layercad`)
#   examples/ -> engine/src/layercad/starters  (copied into a new user's ~/LayerCAD)
# Run after changing the app or the examples. CI fails if these are out of date.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$root/app" && npm run build --silent)
rm -rf "$root/engine/src/layercad/ui" "$root/engine/src/layercad/starters"
cp -R "$root/app/dist" "$root/engine/src/layercad/ui"
mkdir -p "$root/engine/src/layercad/starters"
cp "$root"/examples/*.py "$root/engine/src/layercad/starters/"
echo "package assets synced"

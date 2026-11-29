#!/usr/bin/env bash
# Build a self-contained Python with LayerCAD installed, for LayerCAD.app.
#   desktop/scripts/bundle-python.sh [OUT_DIR]     (default: desktop/build/python)
# Uses a python-build-standalone CPython (what `uv python install` downloads), which is
# relocatable: the app runs it from inside its bundle with no Python on the Mac.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$ROOT/desktop/build/python}"
PY_VERSION="${PY_VERSION:-3.12}"

"$ROOT/scripts/sync-package-assets.sh"            # the built UI + starters go in the package

uv python install "$PY_VERSION" >/dev/null
SRC="$(dirname "$(dirname "$(uv python find --managed-python "$PY_VERSION")")")"
rm -rf "$OUT"
mkdir -p "$(dirname "$OUT")"
SRC="$(cd "$SRC" && pwd -P)"   # uv's "cpython-3.12-..." is a symlink: copy the real folder
cp -R "$SRC/" "$OUT"
# Never modify uv's own Python: everything below must happen inside a real copy.
[ ! -L "$OUT" ] && [ "$(cd "$OUT" && pwd -P)" != "$SRC" ] || { echo "copy failed" >&2; exit 1; }
rm -f "$OUT"/lib/python3*/EXTERNALLY-MANAGED

PY="$OUT/bin/python3"
uv pip install --python "$PY" --no-cache --compile-bytecode "$ROOT/engine"

# Trim what an app never uses (tests, Tk, idle, headers) to keep the download small.
LIB="$(echo "$OUT"/lib/python3.*)"
rm -rf "$OUT/include" "$OUT/share" "$LIB"/test "$LIB"/idlelib "$LIB"/tkinter "$LIB"/turtledemo \
       "$LIB"/ensurepip "$OUT"/lib/tcl* "$OUT"/lib/tk* "$OUT"/lib/itcl* "$OUT"/lib/thread*
find "$LIB/site-packages" -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +
"$PY" -c "import layercad, build123d, manifold3d, lib3mf; print('bundled layercad', layercad.__version__)"
du -sh "$OUT"

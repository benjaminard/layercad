#!/usr/bin/env bash
# One version for all of LayerCAD: the engine package and the desktop app.
#   scripts/set-version.sh 0.2.0
set -euo pipefail
v="${1:?usage: scripts/set-version.sh X.Y.Z}"
[[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version must look like 1.2.3" >&2; exit 1; }
root="$(cd "$(dirname "$0")/.." && pwd)"
sed -i '' -E "3s/^version = \".*\"/version = \"$v\"/" "$root/engine/pyproject.toml"
sed -i '' -E "s/^__version__ = \".*\"/__version__ = \"$v\"/" "$root/engine/src/layercad/__init__.py"
sed -i '' -E "3s/^version = \".*\"/version = \"$v\"/" "$root/desktop/src-tauri/Cargo.toml"
sed -i '' -E "1,6s/\"version\": \"[^\"]*\"/\"version\": \"$v\"/" "$root/desktop/package.json"
sed -i '' -E "1,6s/\"version\": \"[^\"]*\"/\"version\": \"$v\"/" "$root/desktop/src-tauri/tauri.conf.json"
grep -h "version" "$root/engine/pyproject.toml" "$root/desktop/src-tauri/Cargo.toml" | head -2
grep -h "\"version\"" "$root/desktop/package.json" "$root/desktop/src-tauri/tauri.conf.json"
grep -h "__version__" "$root/engine/src/layercad/__init__.py"

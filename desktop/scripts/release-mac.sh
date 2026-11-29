#!/usr/bin/env bash
# Publish a LayerCAD release that installed apps update to.
#   scripts/set-version.sh 0.2.0                      # bump everywhere, commit it
#   desktop/scripts/release-mac.sh "What's new, in a sentence or two"
#
# Builds the app (desktop/scripts/build-mac.sh), then:
#   LayerCAD-<v>-mac-<arch>.dmg           for first installs
#   LayerCAD-<v>-mac-<arch>.app.tar.gz    the update itself, and its .sig
#   latest.json                           the feed every installed app checks
# and publishes them as release v<v> of the public benjaminard/layercad-releases repo.
#
# The update is signed with ~/.tauri/layercad-updater.key (or TAURI_SIGNING_PRIVATE_KEY);
# installed apps carry the public key (tauri.conf.json) and refuse anything else. Keep the
# private key safe and backed up: lose it and existing installs can't update any more.
# SKIP_BUILD=1 reuses the last build.
set -euo pipefail
DESK="$(cd "$(dirname "$0")/.." && pwd)"
NOTES="${1:-Bug fixes and improvements.}"
REPO="${LAYERCAD_RELEASES_REPO:-benjaminard/layercad-releases}"
VERSION="$(grep -m1 '"version"' "$DESK/src-tauri/tauri.conf.json" | sed 's/.*: "\(.*\)".*/\1/')"
ARCH="$(uname -m)"
case "$ARCH" in arm64) PLATFORM=darwin-aarch64 ;; x86_64) PLATFORM=darwin-x86_64 ;; *) echo "unknown arch $ARCH"; exit 1 ;; esac
KEY="${TAURI_SIGNING_PRIVATE_KEY_PATH:-$HOME/.tauri/layercad-updater.key}"

if gh release view "v$VERSION" --repo "$REPO" >/dev/null 2>&1; then
  echo "v$VERSION is already released; bump it first: scripts/set-version.sh X.Y.Z" >&2
  exit 1
fi
[ -n "${SKIP_BUILD:-}" ] || "$DESK/scripts/build-mac.sh"

DIST="$DESK/dist"
DMG="$DIST/LayerCAD-$VERSION-mac-$ARCH.dmg"
TGZ="$DIST/LayerCAD-$VERSION-mac-$ARCH.app.tar.gz"
[ -f "$DMG" ] || { echo "missing $DMG" >&2; exit 1; }

echo "packing the update (from the dmg, so it's exactly what first installs get)"
rm -f "$TGZ" "$TGZ.sig"
MNT="$(hdiutil attach -nobrowse -readonly "$DMG" | tail -1 | awk -F'\t' '{print $NF}')"
COPYFILE_DISABLE=1 tar -C "$MNT" -czf "$TGZ" LayerCAD.app
hdiutil detach -quiet "$MNT"
echo "signing it"
if [ -n "${TAURI_SIGNING_PRIVATE_KEY:-}" ]; then
  (cd "$DESK" && npx tauri signer sign -p "${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}" "$TGZ" >/dev/null)
else
  (cd "$DESK" && npx tauri signer sign -f "$KEY" -p "${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}" "$TGZ" >/dev/null)
fi

URL="https://github.com/$REPO/releases/download/v$VERSION/$(basename "$TGZ")"
python3 - "$VERSION" "$NOTES" "$PLATFORM" "$URL" "$TGZ.sig" "$DIST/latest.json" <<'EOF'
import datetime, json, sys
version, notes, platform, url, sig, out = sys.argv[1:]
json.dump({"version": version, "notes": notes,
           "pub_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "platforms": {platform: {"signature": open(sig).read().strip(), "url": url}}},
          open(out, "w"), indent=2)
EOF

echo "publishing v$VERSION to $REPO"
gh release create "v$VERSION" --repo "$REPO" --title "LayerCAD $VERSION" --notes "$NOTES" \
  "$DMG" "$TGZ" "$TGZ.sig" "$DIST/latest.json"
echo "released: https://github.com/$REPO/releases/tag/v$VERSION"
echo "installed apps will offer it the next time they start (or LayerCAD > Check for Updates…)"

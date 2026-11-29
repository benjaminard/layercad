#!/usr/bin/env bash
# Build LayerCAD.app and a .dmg for macOS (Apple Silicon or Intel: whatever this Mac is).
#   desktop/scripts/build-mac.sh            -> desktop/dist/LayerCAD-<version>-mac-<arch>.dmg
# Env:
#   SKIP_PYTHON=1                  reuse desktop/build/python from a previous run
#   SKIP_DMG=1                     only build the .app (faster while developing)
#   APPLE_SIGNING_IDENTITY="Developer ID Application: Name (TEAMID)"   sign for release
#   APPLE_ID, APPLE_PASSWORD (app-specific), APPLE_TEAM_ID              also notarize
# Without a signing identity the app is ad-hoc signed: it runs on this Mac, and on other
# Macs after right-click > Open the first time.
set -euo pipefail
DESK="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(dirname "$DESK")"
VERSION="$(grep -m1 '"version"' "$DESK/src-tauri/tauri.conf.json" | sed 's/.*: "\(.*\)".*/\1/')"
ARCH="$(uname -m)"
PY="$DESK/build/python"

if [ -z "${SKIP_PYTHON:-}" ] || [ ! -x "$PY/bin/python3" ]; then
  "$DESK/scripts/bundle-python.sh" "$PY"
fi

cd "$DESK"
[ -d node_modules ] || npm install --silent
npx tauri build --bundles app
APP="$DESK/src-tauri/target/release/bundle/macos/LayerCAD.app"

echo "adding Python to the app"
rm -rf "$APP/Contents/Resources/python"
ditto "$PY" "$APP/Contents/Resources/python"      # ditto keeps symlinks and permissions

if [ -n "${APPLE_SIGNING_IDENTITY:-}" ]; then
  echo "signing with $APPLE_SIGNING_IDENTITY"
  ENT="$DESK/src-tauri/entitlements.plist"
  # Inside out: every library and executable in the bundled Python, then the app.
  find "$APP/Contents/Resources/python" -type f \( -name "*.so" -o -name "*.dylib" -o -perm -u+x \) \
    -exec sh -c 'file "$1" | grep -q Mach-O' _ {} \; -print0 |
    xargs -0 codesign --force --timestamp --options runtime --entitlements "$ENT" \
      --sign "$APPLE_SIGNING_IDENTITY"
  codesign --force --timestamp --options runtime --entitlements "$ENT" \
    --sign "$APPLE_SIGNING_IDENTITY" "$APP"
else
  codesign --force --sign - "$APP"
fi
codesign --verify --strict "$APP"
# Don't let Spotlight / "open -a LayerCAD" pick this build copy over the installed app.
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister \
  -u "$APP" 2>/dev/null || true

if [ -n "${SKIP_DMG:-}" ]; then echo "built $APP"; exit 0; fi
mkdir -p "$DESK/dist"
DMG="$DESK/dist/LayerCAD-$VERSION-mac-$ARCH.dmg"
STAGE="$(mktemp -d)"
ditto "$APP" "$STAGE/LayerCAD.app"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname LayerCAD -srcfolder "$STAGE" -format ULMO -ov "$DMG" >/dev/null
rm -rf "$STAGE"

if [ -n "${APPLE_SIGNING_IDENTITY:-}" ]; then
  codesign --force --sign "$APPLE_SIGNING_IDENTITY" "$DMG"
  if [ -n "${APPLE_ID:-}" ]; then
    xcrun notarytool submit "$DMG" --apple-id "$APPLE_ID" --password "$APPLE_PASSWORD" \
      --team-id "$APPLE_TEAM_ID" --wait
    xcrun stapler staple "$DMG"
  fi
fi
echo "built $DMG ($(du -h "$DMG" | cut -f1))"
if [ -z "${KEEP_APP:-}" ]; then
  # Don't leave a second LayerCAD.app around: macOS's index finds it and opens it instead
  # of the one in /Applications (seen: a user "updated" into this build copy). The dmg
  # holds the app; release-mac.sh packs the update from the dmg. KEEP_APP=1 keeps it.
  rm -rf "$DESK/src-tauri/target/release/bundle/macos/LayerCAD.app"
fi

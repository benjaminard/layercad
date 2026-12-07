# desktop/ — LayerCAD.app

A native Mac app around the engine, built with [Tauri 2](https://tauri.app). One download,
no terminal, no Python install: the app carries its own Python with LayerCAD inside.

```
LayerCAD.app/Contents/
  MacOS/layercad-desktop      the Tauri shell (src-tauri/src/main.rs, ~400 lines of Rust)
  Resources/python/           python-build-standalone 3.12 + layercad and its dependencies
```

## What the shell does

1. Shows a splash page (`splash/index.html`).
2. Reuses an engine that's already running (`~/.layercad/server.json` answers `/health`),
   or starts `Resources/python/bin/python3 -m layercad.cli serve` with
   `LAYERCAD_DESKTOP_APP=<bundle>` and `LAYERCAD_PARENT_PID=<app pid>`; its output goes to
   `~/.layercad/logs/engine.log`.
3. Points the window at `http://127.0.0.1:<port>/`: the same web app as `layercad` in a
   browser.
4. On first launch, offers to connect Claude (`layercad setup claude`, run with the bundled
   Python, so Claude's MCP entry points into the app and updates with it).
5. On quit, stops the engine it started (SIGTERM). If the app is killed instead, the engine
   notices the parent is gone and exits by itself (`cli.serve`, `LAYERCAD_PARENT_PID`).

Menus: LayerCAD > Connect to Claude…, Open Models Folder (⇧⌘O); View > Reload (⌘R), Open
in Browser, Show Engine Log.

The engine side knows about the app through `server.json`'s `desktop_app` key:
`layercad open`, and Claude's `open_in_app`, bring the app's window forward (and switch
model) instead of opening a browser tab. With no engine running they launch
/Applications/LayerCAD.app if it's installed (`cli.desktop_app()`; tests set
`LAYERCAD_NO_DESKTOP=1`).

## Build

Needs Rust (`brew install rust`), Node and uv.

```bash
desktop/scripts/build-mac.sh          # -> desktop/dist/LayerCAD-<version>-mac-<arch>.dmg
SKIP_PYTHON=1 SKIP_DMG=1 desktop/scripts/build-mac.sh   # fast rebuild of just the .app
```

`scripts/bundle-python.sh` copies uv's standalone CPython (resolving uv's symlinked folder
name: never modify uv's own copy), installs `engine/` into it, and trims tests/Tk.
Change the version in `src-tauri/tauri.conf.json` (and `Cargo.toml`) when releasing.

**Signing.** Without an Apple Developer ID the app is ad-hoc signed: fine on the Mac that
built it; on other Macs, right-click > Open the first time. With one, set
`APPLE_SIGNING_IDENTITY` (and `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID` to notarize):
the script signs every binary in the bundled Python with the hardened runtime
(`src-tauri/entitlements.plist`), then the app and the dmg. The GitHub workflow
`.github/workflows/desktop.yml` builds the dmg on tags `v*` and uses the same variables as
secrets.

## Releases and updates

Installed apps update themselves. Publishing a release:

```bash
scripts/set-version.sh 0.2.0           # one version everywhere; commit it
desktop/scripts/release-mac.sh "What's new, in a sentence or two"
```

That builds the app, packs `LayerCAD.app` into `LayerCAD-<v>-mac-<arch>.app.tar.gz`, signs
it with `~/.tauri/layercad-updater.key` (minisign, made by `npx tauri signer generate`), and
publishes the dmg, the update, its `.sig` and `latest.json` as release `v<v>` of the public
[benjaminard/layercad-releases](https://github.com/benjaminard/layercad-releases) repo. The
binaries live there, apart from the code repo, so releases stay small and the update
URL never changes.

The app checks `latest.json` (tauri.conf.json > plugins > updater) a few seconds after it
starts, and from LayerCAD > Check for Updates…. It shows the notes, and **Update & Restart**
downloads with progress, verifies the signature against the public key built into the app,
replaces the app, stops the engine and relaunches. Models and settings are untouched.

**The private key is the only way to ship updates to existing installs.** Back up
`~/.tauri/layercad-updater.key` (a password manager is fine). If it's lost, people have
to download a new version by hand once.

We pack the update ourselves (not Tauri's `createUpdaterArtifacts`) because the bundled
Python is added to the app after `tauri build`.

## Testing a build without touching your setup

```bash
open --env LAYERCAD_HOME=$PWD/out/desktop-home desktop/src-tauri/target/release/bundle/macos/LayerCAD.app
```

Put `1` in `out/desktop-home/desktop_claude_asked` first so it doesn't offer to connect
Claude: **Connect to Claude edits your real Claude settings** (they're global, not under
LAYERCAD_HOME), pointing them at whichever build you clicked it in.

## Gotchas

- A WebKit window that's hidden behind others stops painting: a background screenshot can
  show an empty editor and viewer although the app is fine. Bring it to the front first.
- The page must never be cached: it carries the session token, which changes every start
  (`Cache-Control: no-store` on `/`, plus a unique `?s=` query from the shell).
- The window's socket can open before React subscribes: `Engine.onStatus` reports the
  current state immediately.
- Tauri's own drag-drop handler is off so the web app receives dropped STL/STEP files.

## Not done yet

- Windows and Linux builds (Tauri supports both; the Python bundling step needs porting).
- Smaller updates: most releases only change LayerCAD's own Python code (~2 MB), but each
  update downloads the whole app (~290 MB) because Python is bundled inside.
- A smaller download: build123d pulls in large packages (threejs-materials 90 MB, scipy,
  sympy, scikit-learn) the app never uses.

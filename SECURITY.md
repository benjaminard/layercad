# Security

## Reporting a problem

Please report security problems privately through GitHub: the repository's **Security** tab,
then **Report a vulnerability**. Don't open a public issue for them. Include what you did,
what happened, and the LayerCAD version (`layercad --version`).

## What LayerCAD protects, and how

**Models are Python code.** Opening a `.py` model runs it, just like running a script. That's
what makes LayerCAD models readable, editable and parametric, and it's why model code is
fenced in:

| Layer | What it does | Where |
|---|---|---|
| Worker process | Model code never runs in the engine server or the MCP server: it runs in a separate worker that is killed and restarted after a crash or a timeout. `layercad build` / `export` use the same worker. | `engine/src/layercad/server/pool.py` |
| OS sandbox (macOS) | The kernel stops the worker, and any program it starts, from using the network (localhost included), writing outside the models folder, the export folder, LayerCAD's cache and temp folders, starting programs outside Python's and `/Applications`, and asking other apps (the app launcher, AppleScript) to do things for it. | `sandbox.confine_process` |
| Python guard | Gives model code clear errors when it tries the network, other programs or file writes. A seatbelt, not a wall: code can switch it off, which is why the OS sandbox exists. | `sandbox.model_code` |
| Local server | Listens on 127.0.0.1 only. Every connection needs the session token from `~/.layercad/server.json` (mode 600). Requests must use a local host name, and browser WebSockets must come from a local page, so a website can't reach the engine, even by pointing its own domain at 127.0.0.1 (DNS rebinding). | `engine/src/layercad/server/app.py` |
| Workspace confinement | The engine's API reads and writes models only inside the models folder. | `Hub.resolve` / `Hub.inside` |
| Updates | The desktop app installs only updates signed with the release key. | `desktop/src-tauri/tauri.conf.json` |

Bambu Studio's command line can't run inside the sandbox, so when the worker needs it
(complete 3MF settings, MakerWorld's slicer check) it asks the engine to run it. The engine
runs only those two jobs, with preset names or a 3MF from the worker's own folders, and no
model code. See `Worker._host_job`.

## Limits you should know about

- **Linux and Windows have no OS sandbox yet**, only the Python guard. On those systems, read
  a model from someone you don't know before you open it.
- Model code can **read** files your user account can read (models load data files next to
  them). The sandbox keeps it from sending them anywhere or writing them outside the models
  folder, but a model could copy what it reads into its own exports.
- `LAYERCAD_NO_OS_SANDBOX=1` turns the OS sandbox off. Use it only to find out whether the
  sandbox is what's breaking something, and report it if it is.
- STL / 3MF / STEP imports are data, not code: they're parsed by trimesh, lib3mf and
  OpenCascade.

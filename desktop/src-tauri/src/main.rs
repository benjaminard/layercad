//! LayerCAD.app: a native window around the LayerCAD engine.
//!
//! The app bundles its own Python with LayerCAD installed (Contents/Resources/python, made
//! by desktop/scripts/bundle-python.sh). On launch it starts `python -m layercad.cli serve`
//! (or reuses an engine that's already running), waits for ~/.layercad/server.json to
//! answer, then points the window at it. The window shows the same web app as `layercad`
//! in a browser; Claude talks to the same engine over MCP. Quitting stops the engine it
//! started. See desktop/README.md.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::menu::{Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_updater::UpdaterExt;

/// The engine process this app started (None if it reused one that was already running).
struct Engine(Mutex<Option<Child>>);

fn home() -> PathBuf {
    std::env::var_os("LAYERCAD_HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(std::env::var("HOME").unwrap_or_default()).join(".layercad"))
}

fn log_path() -> PathBuf {
    home().join("logs/engine.log")
}

fn state() -> Option<serde_json::Value> {
    serde_json::from_str(&fs::read_to_string(home().join("server.json")).ok()?).ok()
}

fn healthy(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut s) = TcpStream::connect_timeout(&addr, Duration::from_millis(500)) else {
        return false;
    };
    let _ = s.set_read_timeout(Some(Duration::from_secs(2)));
    if s.write_all(b"GET /health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").is_err() {
        return false;
    }
    let mut buf = [0u8; 64];
    let n = s.read(&mut buf).unwrap_or(0);
    String::from_utf8_lossy(&buf[..n]).contains(" 200")
}

/// The port of a running engine that answers (only the one with `pid`, if given).
fn running_port(pid: Option<u32>) -> Option<u16> {
    let st = state()?;
    if let Some(p) = pid {
        if st["pid"].as_u64() != Some(p as u64) {
            return None;
        }
    }
    let port = st["port"].as_u64()? as u16;
    healthy(port).then_some(port)
}

/// The bundled Python, or (when developing with `tauri dev`) desktop/build/python.
fn python(app: &AppHandle) -> PathBuf {
    if let Some(p) = std::env::var_os("LAYERCAD_PYTHON") {
        return PathBuf::from(p);
    }
    if let Ok(res) = app.path().resource_dir() {
        let p = res.join("python/bin/python3");
        if p.exists() {
            return p;
        }
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../build/python/bin/python3")
}

/// .../LayerCAD.app, when running from a bundle.
fn bundle_path(app: &AppHandle) -> Option<PathBuf> {
    let res = app.path().resource_dir().ok()?;
    let b = res.parent()?.parent()?.to_path_buf();
    (b.extension().map(|e| e == "app").unwrap_or(false)).then_some(b)
}

fn python_cmd(app: &AppHandle) -> Command {
    let mut cmd = Command::new(python(app));
    cmd.args(["-m", "layercad.cli"])
        .env("PYTHONNOUSERSITE", "1")
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME");
    if let Some(b) = bundle_path(app) {
        cmd.env("LAYERCAD_DESKTOP_APP", b);
    }
    // the engine exits on its own if this app goes away without stopping it (crash, kill)
    cmd.env("LAYERCAD_PARENT_PID", std::process::id().to_string());
    cmd
}

fn tail_log() -> String {
    let s = fs::read_to_string(log_path()).unwrap_or_default();
    let lines: Vec<&str> = s.lines().collect();
    let start = lines.len().saturating_sub(25);
    format!("{}\n\n(full log: {})", lines[start..].join("\n"), log_path().display())
}

fn start_engine(app: &AppHandle) -> Result<u16, String> {
    // Already running (e.g. `layercad` in a terminal): use it rather than start a second.
    if let Some(port) = running_port(None) {
        return Ok(port);
    }
    let py = python(app);
    if !py.exists() {
        return Err(format!("The bundled Python is missing: {}", py.display()));
    }
    fs::create_dir_all(home().join("logs")).map_err(|e| e.to_string())?;
    let log = fs::File::create(log_path()).map_err(|e| e.to_string())?;
    let child = python_cmd(app)
        .arg("serve")
        .stdin(Stdio::null())
        .stdout(log.try_clone().map_err(|e| e.to_string())?)
        .stderr(log)
        .spawn()
        .map_err(|e| format!("Couldn't start {}: {e}", py.display()))?;
    let pid = child.id();
    *app.state::<Engine>().0.lock().unwrap() = Some(child);
    let t0 = Instant::now();
    while t0.elapsed() < Duration::from_secs(90) {
        if let Some(port) = running_port(Some(pid)) {
            return Ok(port);
        }
        if let Some(c) = app.state::<Engine>().0.lock().unwrap().as_mut() {
            if let Ok(Some(status)) = c.try_wait() {
                return Err(format!("The engine stopped ({status}).\n\n{}", tail_log()));
            }
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    Err(format!("The engine took too long to start.\n\n{}", tail_log()))
}

/// Stop the engine we started: SIGTERM first so it cleans up server.json.
fn stop_engine(app: &AppHandle) {
    if let Some(mut c) = app.state::<Engine>().0.lock().unwrap().take() {
        unsafe {
            libc::kill(c.id() as i32, libc::SIGTERM);
        }
        let t0 = Instant::now();
        while t0.elapsed() < Duration::from_secs(5) {
            if let Ok(Some(_)) = c.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = c.kill();
    }
}

fn run_cli(app: &AppHandle, args: &[&str]) -> Result<String, String> {
    let out = python_cmd(app).args(args).output().map_err(|e| e.to_string())?;
    let text = String::from_utf8_lossy(&out.stdout).to_string();
    if out.status.success() {
        Ok(text)
    } else {
        Err(text + &String::from_utf8_lossy(&out.stderr))
    }
}

fn asked_flag() -> PathBuf {
    home().join("desktop_claude_asked")
}

/// Register LayerCAD as a tool in Claude Code and the Claude desktop app.
fn connect_claude(app: &AppHandle, first_run: bool) {
    let app = app.clone();
    std::thread::spawn(move || {
        let _ = fs::create_dir_all(home());
        let _ = fs::write(asked_flag(), "1");
        let title = "Connect to Claude";
        if let Some(b) = bundle_path(&app) {
            let p = b.to_string_lossy();
            if p.starts_with("/Volumes/") || p.contains("AppTranslocation") {
                if !first_run {
                    app.dialog()
                        .message("Move LayerCAD to your Applications folder, open it from there, \
                                  and connect again. Claude needs to know where LayerCAD lives.")
                        .title(title)
                        .kind(MessageDialogKind::Warning)
                        .blocking_show();
                }
                return;
            }
        }
        let question = if first_run {
            "Connect LayerCAD to Claude?\n\nThen you can ask Claude (Claude Code or the Claude \
             app) to design parts, and watch them appear here. Your other Claude settings are \
             kept, and a backup is made first. You can do this later from the LayerCAD menu."
                .to_string()
        } else {
            let preview = run_cli(&app, &["setup", "claude", "--dry-run"]).unwrap_or_else(|e| e);
            format!("LayerCAD will add itself as a tool for Claude. Your other Claude settings \
                     are kept, and a backup is made first.\n\n{preview}")
        };
        let yes = app
            .dialog()
            .message(question)
            .title(title)
            .buttons(MessageDialogButtons::OkCancelCustom(
                "Connect".into(),
                if first_run { "Not now".into() } else { "Cancel".into() },
            ))
            .blocking_show();
        if !yes {
            return;
        }
        let (msg, kind) = match run_cli(&app, &["setup", "claude"]) {
            Ok(s) => (s, MessageDialogKind::Info),
            Err(s) => (s, MessageDialogKind::Error),
        };
        app.dialog().message(msg).title(title).kind(kind).blocking_show();
    });
}

fn open_path(p: &std::path::Path) {
    let _ = Command::new("open").arg(p).spawn();
}

fn build_menu(app: &AppHandle) -> tauri::Result<Menu<tauri::Wry>> {
    let sep = || PredefinedMenuItem::separator(app);
    let connect = MenuItem::with_id(app, "connect_claude", "Connect to Claude…", true, None::<&str>)?;
    let updates = MenuItem::with_id(app, "check_updates", "Check for Updates…", true, None::<&str>)?;
    let folder = MenuItem::with_id(app, "models_folder", "Open Models Folder", true, Some("CmdOrCtrl+Shift+O"))?;
    let browser = MenuItem::with_id(app, "open_browser", "Open in Browser", true, None::<&str>)?;
    let log = MenuItem::with_id(app, "engine_log", "Show Engine Log", true, None::<&str>)?;
    let reload = MenuItem::with_id(app, "reload", "Reload", true, Some("CmdOrCtrl+R"))?;
    let app_menu = Submenu::with_items(
        app,
        "LayerCAD",
        true,
        &[
            &PredefinedMenuItem::about(app, None, None)?,
            &updates,
            &sep()?,
            &connect,
            &folder,
            &sep()?,
            &PredefinedMenuItem::hide(app, None)?,
            &PredefinedMenuItem::hide_others(app, None)?,
            &PredefinedMenuItem::show_all(app, None)?,
            &sep()?,
            &PredefinedMenuItem::quit(app, None)?,
        ],
    )?;
    let edit = Submenu::with_items(
        app,
        "Edit",
        true,
        &[
            &PredefinedMenuItem::undo(app, None)?,
            &PredefinedMenuItem::redo(app, None)?,
            &sep()?,
            &PredefinedMenuItem::cut(app, None)?,
            &PredefinedMenuItem::copy(app, None)?,
            &PredefinedMenuItem::paste(app, None)?,
            &PredefinedMenuItem::select_all(app, None)?,
        ],
    )?;
    let view = Submenu::with_items(
        app,
        "View",
        true,
        &[&reload, &browser, &log, &sep()?, &PredefinedMenuItem::fullscreen(app, None)?],
    )?;
    let window = Submenu::with_items(
        app,
        "Window",
        true,
        &[
            &PredefinedMenuItem::minimize(app, None)?,
            &PredefinedMenuItem::maximize(app, None)?,
            &sep()?,
            &PredefinedMenuItem::close_window(app, None)?,
        ],
    )?;
    Menu::with_items(app, &[&app_menu, &edit, &view, &window])
}

/// A small status line at the bottom of the window (update download progress).
/// Empty text removes it.
fn status(app: &AppHandle, text: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let js = format!(
            r#"(function(t){{var d=document.getElementById('__lc_update');if(!t){{if(d)d.remove();return}}if(!d){{d=document.createElement('div');d.id='__lc_update';d.style.cssText='position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:99999;background:#1f2b3d;color:#dfe8f5;border:1px solid #3a5a8a;border-radius:8px;padding:8px 14px;font:13px -apple-system,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.5)';document.body.appendChild(d)}}d.textContent=t}})({})"#,
            serde_json::to_string(text).unwrap()
        );
        let _ = w.eval(&js);
    }
}

/// Look for a newer LayerCAD on the update feed (tauri.conf.json > plugins > updater).
/// Updates are signed; the updater refuses anything not signed with LayerCAD's key.
/// `manual`: from the menu, so also say "you're up to date" and report errors.
fn check_for_updates(app: &AppHandle, manual: bool) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let title = "Software Update";
        let say = |app: &AppHandle, msg: String, kind: MessageDialogKind| {
            let a = app.clone();
            tauri::async_runtime::spawn_blocking(move || {
                a.dialog().message(msg).title(title).kind(kind).blocking_show();
            });
        };
        let checked = match app.updater() {
            Ok(u) => u.check().await.map_err(|e| e.to_string()),
            Err(e) => Err(e.to_string()),
        };
        let update = match checked {
            Ok(Some(u)) => u,
            Ok(None) => {
                if manual {
                    let v = app.package_info().version.to_string();
                    say(&app, format!("LayerCAD {v} is the latest version."), MessageDialogKind::Info);
                }
                return;
            }
            Err(e) => {
                if manual {
                    say(&app, format!("Couldn't check for updates: {e}"), MessageDialogKind::Error);
                }
                return;
            }
        };
        let version = update.version.clone();
        let notes = update.body.clone().unwrap_or_default();
        let question = format!(
            "LayerCAD {} is available. You have {}.\n\n{}\n\nUpdate now? LayerCAD restarts when \
             it's done; your models and settings stay as they are.",
            version, update.current_version, notes.trim()
        );
        let a = app.clone();
        let yes = tauri::async_runtime::spawn_blocking(move || {
            a.dialog()
                .message(question)
                .title(title)
                .buttons(MessageDialogButtons::OkCancelCustom("Update & Restart".into(), "Later".into()))
                .blocking_show()
        })
        .await
        .unwrap_or(false);
        if !yes {
            return;
        }
        let progress_app = app.clone();
        let (mut got, mut shown) = (0u64, u64::MAX);
        status(&app, &format!("Downloading LayerCAD {version}…"));
        let result = update
            .download_and_install(
                move |chunk, total| {
                    got += chunk as u64;
                    if let Some(t) = total.filter(|t| *t > 0) {
                        let pct = got * 100 / t;
                        if pct != shown {
                            shown = pct;
                            status(&progress_app, &format!("Downloading LayerCAD {version}… {pct}%"));
                        }
                    }
                },
                || {},
            )
            .await;
        match result {
            Ok(()) => {
                status(&app, "Installed. Restarting LayerCAD…");
                stop_engine(&app);
                app.restart();
            }
            Err(e) => {
                status(&app, "");
                say(&app, format!("The update didn't install: {e}"), MessageDialogKind::Error);
            }
        }
    });
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Engine(Mutex::new(None)))
        .menu(|app| build_menu(app))
        .on_menu_event(|app, event| match event.id().as_ref() {
            "connect_claude" => connect_claude(app, false),
            "check_updates" => check_for_updates(app, true),
            "models_folder" => {
                if let Some(ws) = state().and_then(|s| s["workspace"].as_str().map(PathBuf::from)) {
                    open_path(&ws);
                }
            }
            "open_browser" => {
                if let Some(port) = running_port(None) {
                    let _ = Command::new("open").arg(format!("http://127.0.0.1:{port}/")).spawn();
                }
            }
            "engine_log" => open_path(&log_path()),
            "reload" => {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.eval("location.reload()");
                }
            }
            _ => {}
        })
        .setup(|app| {
            let win = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("LayerCAD")
                .inner_size(1440.0, 920.0)
                .min_inner_size(900.0, 600.0)
                // let the web app receive dropped STL/STEP/3MF files itself
                .disable_drag_drop_handler()
                .build()?;
            let handle = app.handle().clone();
            std::thread::spawn(move || match start_engine(&handle) {
                Ok(port) => {
                    // a unique query so WebKit never shows a cached page with an old token
                    let t = std::time::SystemTime::now()
                        .duration_since(std::time::UNIX_EPOCH)
                        .map(|d| d.as_millis())
                        .unwrap_or(0);
                    let url = Url::parse(&format!("http://127.0.0.1:{port}/?s={t}")).unwrap();
                    let _ = win.navigate(url);
                    if !asked_flag().exists() {
                        std::thread::sleep(Duration::from_millis(1500));
                        connect_claude(&handle, true);
                    } else if bundle_path(&handle).is_some() {
                        // a quiet check a few seconds after start; it only speaks up if
                        // there's a newer version (not from `tauri dev` / a raw binary)
                        std::thread::sleep(Duration::from_secs(4));
                        check_for_updates(&handle, false);
                    }
                }
                Err(e) => {
                    let _ = win.eval(&format!("showError({})", serde_json::to_string(&e).unwrap()));
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building LayerCAD")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                stop_engine(app);
            }
        });
}

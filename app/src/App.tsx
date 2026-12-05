import Editor, { loader, type OnMount } from "@monaco-editor/react";
// Only the editor core and Python, not Monaco's 80 other languages.
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  engine,
  type Strength,
  type SupportPlan,
  type BuildResult,
  type Finding,
  type MeshBody,
  type ModelRef,
  type ParamSpec,
} from "./engine";
import { Viewer, type ColorMode, type Cut, type Pick } from "./Viewer";

// Bundle Monaco locally (no CDN): the app must work offline.
self.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });

type Profiles = {
  printers: Record<string, { name: string; build_volume: [number, number, number]; slicer: string }>;
  materials: Record<string, { name: string; max_overhang_deg: number }>;
};

type SelInfo = {
  var: string;
  hole?: boolean;
  body: string;
  kind: "face" | "edge";
  index: number;
  selector: string;
  type: string;
  area?: number;
  length?: number;
  flat?: boolean;
};

const SLICER_NAMES: Record<string, string> = { bambu: "Bambu Studio", orca: "OrcaSlicer", prusa: "PrusaSlicer" };

function fmtTime(s: number): string {
  const m = Math.round(s / 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
}

export default function App() {
  const [connected, setConnected] = useState(false);
  const [models, setModels] = useState<string[]>([]);
  const [profiles, setProfiles] = useState<Profiles | null>(null);
  const [path, setPath] = useState<string>("");
  const [code, setCode] = useState("");
  const [saved, setSaved] = useState("");
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [printer, setPrinter] = useState("bambu_p1s");
  const defaultPrinter = useRef("bambu_p1s");
  const [material, setMaterial] = useState("pla");
  const [supportFree, setSupportFree] = useState(false);
  const [plan, setPlan] = useState<SupportPlan | null>(null);
  // the slicer check (OrcaSlicer): print time, grams, cost, supports
  const [slice, setSlice] = useState<{ summary: string; time_s: number; weight_g: number; cost: number;
    support_g: number } | null>(null);
  const [strength, setStrength] = useState<Strength | null>(null);   // will it hold?
  const [testing, setTesting] = useState(false);
  const [slicing, setSlicing] = useState(false);
  // fit calibration (the fit gauge): measured fits per printer + material + nozzle
  type Cal = { printer: string; material: string; nozzle: number; measured: string | null;
    fits: Record<string, number>; gauge_model: string; gauge_labels: number[] };
  const [cal, setCal] = useState<Cal | null>(null);
  const [calOpen, setCalOpen] = useState(false);
  const [calVersion, setCalVersion] = useState(0);
  const [reading, setReading] = useState({ press: 5, sliding: 20, loose: 30 });
  const planRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (plan) planRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [plan]);
  const [history, setHistory] = useState<
    { id: string; time: string; by: string; note: string; lines: number }[] | null
  >(null);
  const loadHistory = useCallback(async () => {
    if (!path) return;
    const r = await engine.call<{ versions: { id: string; time: string; by: string; note: string; lines: number }[] }>(
      "history",
      { path },
    );
    setHistory(r.versions);
  }, [path]);
  const [planBusy, setPlanBusy] = useState(false);
  const [result, setResult] = useState<BuildResult | null>(null);
  const [meshes, setMeshes] = useState<MeshBody[]>([]);
  const [plates, setPlates] = useState<[number, number][]>([]);
  // models made from a photo load "imports/<photo>.outlines.json": show its check image
  const traceImage = useMemo(() => {
    const m = /traced\("(imports\/[^"]+)\.outlines\.json"/.exec(code);
    return m ? `${m[1]}.trace.png` : null;
  }, [code]);
  // Assembled: the model as designed. Print plate: exactly what the 3MF export holds,
  // each piece lying as it prints, packed over as many plates as needed.
  const [viewMode, setViewMode] = useState<"assembled" | "plate">("assembled");
  const shownLayout = useRef<string>("");   // the layout of the meshes on screen now
  const [cut, setCut] = useState<Cut>(null);
  const [cutMm, setCutMm] = useState(0);
  const [blocked, setBlocked] = useState("");   // why the print checks stopped "open in slicer"
  const [sending, setSending] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pick, setPick] = useState<Pick>(null);
  const [sel, setSel] = useState<SelInfo | null>(null);
  const [pickMode, setPickMode] = useState<"face" | "edge">("face");
  const [colorMode, setColorMode] = useState<ColorMode>("body");
  const [focusFinding, setFocusFinding] = useState<Finding | null>(null);
  const [toast, setToast] = useState<string>("");
  const [aiNote, setAiNote] = useState<string>("");
  const [workspace, setWorkspace] = useState("");
  const pendingParams = useRef<Record<string, unknown> | null>(null);
  const editorRef = useRef<Parameters<OnMount>[0] | null>(null);
  const buildSeq = useRef(0);
  const dirty = code !== saved;

  const ref = useCallback(
    (withCode: boolean): ModelRef => ({
      path,
      params,
      printer,
      material,
      support_free: supportFree,
      ...(withCode && dirty ? { code } : {}),
    }),
    [path, params, printer, material, supportFree, code, dirty],
  );

  // --- connection, model list, profiles ---------------------------------------------
  useEffect(() => engine.onStatus(setConnected), []);
  useEffect(() => {
    if (!connected) return;
    engine.call<string[]>("list_models").then((m) => {
      setModels(m);
      // ?model=hook opens a specific model (used by `layercad open hook` and the AI).
      let q = new URLSearchParams(location.search).get("model") ?? "";
      if (q && !/\.(py|scad)$/.test(q)) q += ".py";
      setPath((p) => p || (m.includes(q) ? q : "") || m[0] || "");
    });
    engine.call<Profiles>("profiles").then(setProfiles);
    engine
      .call<{ workspace: string; printer: string; material: string; support_free: boolean }>("info")
      .then((i) => {
        setWorkspace(i.workspace);
        setPrinter(i.printer);
        defaultPrinter.current = i.printer;
        setMaterial(i.material);
        setSupportFree(i.support_free);
      });
  }, [connected]);

  const flash = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3500);
  };

  // --- load a model's code ---------------------------------------------------------------
  const load = useCallback(async (p: string) => {
    const r = await engine.call<{ code: string }>("read_model", { path: p });
    setCode(r.code);
    setSaved(r.code);
    // a model can name its printer (`printer = "bambu_p1p"`); otherwise the default
    const m = /^printer\s*=\s*["']([\w.-]+)["']/m.exec(r.code);
    setPrinter(m ? m[1] : defaultPrinter.current);
  }, []);
  useEffect(() => {
    if (!path) return;
    setParams(pendingParams.current ?? {});
    pendingParams.current = null;
    setPick(null);
    load(path);
  }, [path, load]);

  // --- build (debounced; uses unsaved code so the preview is live while typing) -------
  useEffect(() => {
    if (!path || !code) return;
    const seq = ++buildSeq.current;
    const t = setTimeout(async () => {
      setBusy(true);
      try {
        const r = await engine.call<BuildResult>("build", { model: ref(true) });
        if (seq !== buildSeq.current) return;
        setResult(r);
        if (r.ok) {
          const layout = viewMode === "plate" ? "plate" : "designed";
          const m = await engine.call<{ bodies: MeshBody[]; plates?: [number, number][] }>("meshes", {
            model: ref(true),
            layout,
          });
          if (seq === buildSeq.current) {
            setMeshes(m.bodies);
            setPlates(m.plates ?? []);
            shownLayout.current = layout;
          }
        }
      } catch (e) {
        if (seq === buildSeq.current) flash(String(e));
      } finally {
        if (seq === buildSeq.current) setBusy(false);
      }
    }, 450);
    return () => clearTimeout(t);
  }, [path, code, params, printer, material, supportFree, ref, viewMode, calVersion]);

  useEffect(() => {
    setPlan(null);
    setHistory(null);
  }, [path]);
  useEffect(() => {
    setSlice(null);
    setStrength(null);
  }, [path, code, params, printer, material]);
  const runStrength = async () => {
    setTesting(true);
    try {
      setStrength(await engine.call<Strength>("strength", { model: ref(true), picture: true }));
    } catch (e) {
      flash(String(e).replace("Error: ", "").replace("ValueError: ", ""));
    } finally {
      setTesting(false);
    }
  };
  useEffect(() => {
    if (!connected) return;
    engine.call<Cal>("calibration", { printer, material }).then(setCal).catch(() => {});
  }, [connected, printer, material, calVersion]);
  useEffect(
    () =>
      engine.on((ev: any) => {
        if (ev.event === "calibration_changed") setCalVersion((v) => v + 1);
      }),
    [],
  );
  const saveCal = async (reset = false) => {
    try {
      const r = await engine.call<Cal>(reset ? "calibration_reset" : "calibrate", {
        printer, material, ...(reset ? {} : reading),
      });
      setCal(r);
      setCalVersion((v) => v + 1);
      flash(reset ? "Back to the default fits." : "Saved. Every model now uses your printer's real fits.");
    } catch (e) {
      flash(String(e).replace("Error: ", "").replace("ValueError: ", ""));
    }
  };
  const runSlice = async () => {
    setSlicing(true);
    try {
      setSlice(await engine.call("slice", { model: ref(true) }));
    } catch (e) {
      flash(String(e).replace("Error: ", "").replace("RuntimeError: ", ""));
    } finally {
      setSlicing(false);
    }
  };

  const makeSupportFree = async () => {
    setPlanBusy(true);
    try {
      setPlan(await engine.call<SupportPlan>("support_free", { model: ref(true) }));
    } catch (e) {
      flash(String(e));
    } finally {
      setPlanBusy(false);
    }
  };

  // --- app_snapshot: let Claude see what the app shows, without screen control ----------
  const snapState = useRef<Record<string, unknown>>({});
  snapState.current = {
    model: path || null,
    params,
    printer,
    material,
    support_free: supportFree,
    view: `${viewMode === "plate" ? `print plate (${plates.length} plate(s))` : "assembled"}, ${colorMode === "overhang" ? "overhang colours" : "body colours"}`,
    connected,
    building: busy,
    unsaved_edits: code !== saved,
    build: result
      ? result.ok
        ? {
            ok: true,
            verdict: result.checks.verdict,
            supports_needed: result.checks.supports.needed,
            findings: result.checks.findings.map((f) => `[${f.severity}] ${f.body}: ${f.message}`),
            warnings: result.warnings,
          }
        : { ok: false, error: result.summary }
      : null,
    bodies_shown: meshes.map((m) => m.name),
    cut: cut ? `${cut.axis} at ${cutMm.toFixed(1)} mm` : null,
    support_plan_open: !!plan,
    photo_trace_card: traceImage,
    message: toast || null,
    window: { width: window.innerWidth, height: window.innerHeight, visible: document.visibilityState },
  };
  useEffect(
    () =>
      engine.on(async (ev: any) => {
        if (ev.event !== "snapshot_request") return;
        if (ev.view === "assembled" || ev.view === "plate") {
          // switch the view, then wait (up to ~9 s) for its meshes to be on screen
          setViewMode(ev.view);
          if (ev.view === "assembled") setColorMode("body");
          const want = ev.view === "plate" ? "plate" : "designed";
          for (let i = 0; i < 90 && shownLayout.current !== want; i++) {
            await new Promise((r) => setTimeout(r, 100));
          }
          await new Promise((r) => setTimeout(r, 300));   // let the camera re-fit
        }
        let png = "";
        try {
          png = ((window as any).__layercadCapture?.() ?? "").replace(/^data:image\/png;base64,/, "");
        } catch {
          png = "";
        }
        engine.call("snapshot_reply", { id: ev.id, png_base64: png, state: snapState.current }).catch(() => {});
      }),
    [],
  );

  // --- live updates from disk and from the AI -----------------------------------------
  useEffect(
    () =>
      engine.on(async (ev) => {
        if (ev.event === "file_changed") {
          engine.call<string[]>("list_models").then(setModels);
          if (pathMatches(ev.path, path)) {
            const r = await engine.call<{ code: string }>("read_model", { path: ev.path });
            setSaved(r.code);
            setCode((cur) => (cur === saved ? r.code : cur)); // don't clobber unsaved edits
            if (ev.by === "mcp") setAiNote("Claude updated this model");
            if (history) loadHistory();
          }
        } else if (ev.event === "focus" && ev.by !== "app") {
          const abs = ev.model.path;
          const rel = workspace && abs.startsWith(workspace + "/") ? abs.slice(workspace.length + 1) : abs;
          const p = ev.model.params && Object.keys(ev.model.params).length ? ev.model.params : null;
          if (!pathMatches(abs, path)) {
            pendingParams.current = p; // applied once the new model has loaded
            setModels((ms) => (ms.includes(rel) ? ms : [...ms, rel].sort()));
            setPath(rel);
          } else if (p) setParams(p);
          if (ev.by === "mcp") setAiNote("Claude is working on this model");
        }
      }),
    [path, saved, workspace, history, loadHistory],
  );
  useEffect(() => {
    if (!aiNote) return;
    const t = setTimeout(() => setAiNote(""), 4000);
    return () => clearTimeout(t);
  }, [aiNote]);

  // --- error markers in the editor ------------------------------------------------------
  useEffect(() => {
    const ed = editorRef.current;
    const model = ed?.getModel();
    if (!model) return;
    const marks: monaco.editor.IMarkerData[] = [];
    if (result && !result.ok && result.error.line) {
      marks.push({
        severity: monaco.MarkerSeverity.Error,
        message: result.error.message + (result.error.hint ? `\n${result.error.hint}` : ""),
        startLineNumber: result.error.line,
        endLineNumber: result.error.line,
        startColumn: 1,
        endColumn: model.getLineMaxColumn(result.error.line),
      });
    }
    monaco.editor.setModelMarkers(model, "layercad", marks);
  }, [result]);

  // --- picking -> selector -----------------------------------------------------------------
  useEffect(() => {
    if (!pick) {
      setSel(null);
      return;
    }
    engine
      .call<SelInfo>("selector", { model: ref(true), ...pick })
      .then(setSel)
      .catch((e) => flash(String(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pick]);

  const save = useCallback(async () => {
    if (!path) return;
    await engine.call("write_model", { path, code });
    setSaved(code);
    flash("Saved");
  }, [path, code]);

  // Feature lines (fillet, hole...) go just above model()'s `return`; a bare selector goes
  // at the cursor.
  const insert = (text: string, beforeReturn = false) => {
    const ed = editorRef.current;
    if (!ed) return;
    const model = ed.getModel()!;
    let line = ed.getPosition()?.lineNumber ?? model.getLineCount();
    if (beforeReturn) {
      for (let i = model.getLineCount(); i >= 1; i--) {
        if (/^\s+return\b/.test(model.getLineContent(i))) {
          line = i;
          break;
        }
      }
    }
    const indent = model.getLineContent(line).match(/^\s*/)?.[0] || "    ";
    ed.executeEdits("layercad", [
      { range: new monaco.Range(line, 1, line, 1), text: `${indent}${text}\n` },
    ]);
    ed.focus();
  };

  const doExport = async (fmt: "3mf" | "stl" | "step") => {
    const out = path.replace(/\.(py|scad)$/, `.${fmt}`);
    const r = await engine.call<{ ok: boolean; summary: string }>("export", {
      model: ref(true),
      out: out.split("/").pop(),
      format: fmt,
    });
    flash(r.summary.split("\n")[0]);
  };

  // Export the 3MF and open it in the printer's slicer, ready to print.
  const openInSlicer = async (force = false) => {
    setSending(true);
    try {
      const r = await engine.call<{ ok: boolean; summary: string; opened_in?: string }>("open_in_slicer", {
        model: ref(true),
        force,
      });
      setBlocked(r.ok ? "" : r.summary);
      if (r.ok) flash(`Opened in ${r.opened_in}. Check it there and print.`);
    } catch (e) {
      flash(String(e).replace("Error: ", "").replace("RuntimeError: ", ""));
    } finally {
      setSending(false);
    }
  };
  useEffect(() => setBlocked(""), [path, code, params, printer, material]);

  const highlight = useMemo(() => {
    const h: Record<string, number[]> = {};
    if (!result?.ok) return h;
    const list = focusFinding ? [focusFinding] : result.checks.findings;
    for (const f of list) {
      if (f.severity === "info" && !focusFinding) continue;
      (h[f.body] ??= []).push(...f.faces);
    }
    return h;
  }, [result, focusFinding]);

  const bv = profiles?.printers[printer]?.build_volume ?? [256, 256, 256];
  const maxOverhang = profiles?.materials[material]?.max_overhang_deg ?? 45;
  const paramSpecs: ParamSpec[] = result?.ok ? result.params : [];
  const values = result?.ok ? result.values : {};

  return (
    <div className="app">
      <header>
        <div className="brand">LayerCAD</div>
        <select value={path} onChange={(e) => setPath(e.target.value)}>
          {models.map((m) => (
            <option key={m}>{m}</option>
          ))}
        </select>
        <select value={printer} onChange={(e) => setPrinter(e.target.value)} title="Printer">
          {profiles &&
            Object.entries(profiles.printers).map(([k, v]) => (
              <option key={k} value={k}>
                {v.name}
              </option>
            ))}
        </select>
        <select value={material} onChange={(e) => setMaterial(e.target.value)} title="Material">
          {profiles &&
            Object.entries(profiles.materials).map(([k, v]) => (
              <option key={k} value={k}>
                {v.name}
              </option>
            ))}
        </select>
        <button
          className={`fits-chip ${cal?.measured ? "measured" : ""}`}
          title={cal?.measured ? `Fits measured on ${cal.measured}` : "Fits are the defaults: measure yours with the fit gauge"}
          onClick={() => setCalOpen((o) => !o)}
        >
          {cal?.measured ? "Fits ✓" : "Fits: default"}
        </button>
        <label className="toggle" title="Treat overhangs that need support as errors">
          <input type="checkbox" checked={supportFree} onChange={(e) => setSupportFree(e.target.checked)} />
          Support-free
        </label>
        <div className="spacer" />
        {aiNote && <span className="ai-note">● {aiNote}</span>}
        <button
          onClick={() => openInSlicer(false)}
          className="primary"
          disabled={sending || !result?.ok}
          title="Export the 3MF with colours and print settings, and open it in your slicer"
        >
          {sending ? "Opening…" : `Open in ${SLICER_NAMES[profiles?.printers[printer]?.slicer ?? ""] ?? "slicer"}`}
        </button>
        <button onClick={() => doExport("3mf")}>3MF</button>
        <button onClick={() => doExport("stl")}>STL</button>
        <button onClick={() => doExport("step")}>STEP</button>
        <span className={`dot ${connected ? "up" : "down"}`} title={connected ? "Engine connected" : "Engine offline"} />
      </header>

      <main>
        <section className="code">
          <div className="pane-title">
            {path || "no model"} {dirty && <span className="dirty">● unsaved</span>}
            <button onClick={() => (history ? setHistory(null) : loadHistory())}>
              {history ? "Hide history" : "History"}
            </button>
            <button onClick={save} disabled={!dirty}>
              Save ⌘S
            </button>
          </div>
          {history && (
            <div className="history">
              {history.length === 0 && <p className="muted">No earlier versions yet. Every save, Claude edit and fix is kept here.</p>}
              {history.map((v) => (
                <div key={v.id} className="version">
                  <span>
                    {v.time.slice(5, 16)} <span className="muted">before a change by {v.by}</span>
                  </span>
                  <span className="row">
                    <button
                      onClick={async () => {
                        const r = await engine.call<{ code: string }>("history_read", { path, version: v.id });
                        setCode(r.code);
                        flash("Showing that version (unsaved). Save to keep it, or reload to go back.");
                      }}
                    >
                      Preview
                    </button>
                    <button
                      className="primary"
                      onClick={async () => {
                        await engine.call("restore", { path, version: v.id });
                        flash("Restored. The version you replaced is in history too.");
                        loadHistory();
                      }}
                    >
                      Restore
                    </button>
                  </span>
                </div>
              ))}
            </div>
          )}
          <div className="editor-wrap">
          <Editor
            height="100%"
            language="python"
            theme="vs-dark"
            value={code}
            onChange={(v) => setCode(v ?? "")}
            onMount={(ed) => {
              editorRef.current = ed;
              ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () =>
                document.getElementById("save-proxy")?.click(),
              );
            }}
            options={{ fontSize: 13, minimap: { enabled: false }, scrollBeyondLastLine: false, tabSize: 4 }}
          />
          </div>
          <button id="save-proxy" hidden onClick={save} />
        </section>

        <section
          className="view"
          onDragOver={(e) => e.preventDefault()}
          onDrop={async (e) => {
            e.preventDefault();
            const all = Array.from(e.dataTransfer.files);
            const f = all[0];
            if (!f) return;
            const photoRe = /\.(jpe?g|png|heic|heif|webp)$/i;
            const isPhoto = photoRe.test(f.name);
            // several photos dropped together = the scan rig's top, front and side photos
            const more = isPhoto ? all.slice(1).filter((x) => photoRe.test(x.name)) : [];
            flash(
              more.length
                ? `Scanning the object in ${all.length} photos…`
                : isPhoto
                  ? `Measuring the objects in ${f.name}…`
                  : `Importing ${f.name}…`,
            );
            const b64 = async (x: File) => {
              const buf = new Uint8Array(await x.arrayBuffer());
              let bin = "";
              for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
              return btoa(bin);
            };
            try {
              const extra = await Promise.all(more.map(async (x) => ({ filename: x.name, data_base64: await b64(x) })));
              const r = await engine.call<{ model: string; objects?: number; scan?: boolean; warnings?: string[] }>(
                "import_file", { filename: f.name, data_base64: await b64(f), more: extra });
              const m = await engine.call<string[]>("list_models");
              setModels(m);
              setPath(r.model);
              flash(
                r.scan
                  ? `Scanned ${r.objects} object(s) into ${r.model}: outlines and heights measured. Check the scan image.`
                  : r.objects !== undefined
                    ? `Traced ${r.objects} object(s) into ${r.model}. Check the outlines, then set their height.`
                    : `Imported as ${r.model}. Edit the code to remix it.`,
              );
            } catch (err) {
              flash(String(err));
            }
          }}
        >
          <div className="view-tools">
            <div className="seg">
              <button className={pickMode === "face" ? "on" : ""} onClick={() => setPickMode("face")}>
                Pick faces
              </button>
              <button className={pickMode === "edge" ? "on" : ""} onClick={() => setPickMode("edge")}>
                Pick edges
              </button>
            </div>
            <div className="seg">
              <button
                className={viewMode === "assembled" ? "on" : ""}
                title="The model as designed"
                onClick={() => {
                  setViewMode("assembled");
                  if (colorMode === "overhang") setColorMode("body");
                }}
              >
                Assembled
              </button>
              <button
                className={viewMode === "plate" ? "on" : ""}
                title="What goes to the printer: each piece as it prints, on as many plates as needed"
                onClick={() => setViewMode("plate")}
              >
                Print plate{plates.length > 1 ? `s (${plates.length})` : ""}
              </button>
            </div>
            <div className="seg">
              <button className={colorMode === "body" ? "on" : ""} onClick={() => setColorMode("body")}>
                Colours
              </button>
              <button
                className={colorMode === "overhang" ? "on" : ""}
                title="Overhangs only make sense as printed, so this shows the print plate"
                onClick={() => {
                  setColorMode("overhang");
                  setViewMode("plate");
                }}
              >
                Overhangs
              </button>
            </div>
            <div className="seg" title="Cut the model open to look inside">
              {(["x", "y", "z"] as const).map((a) => (
                <button
                  key={a}
                  className={cut?.axis === a ? "on" : ""}
                  onClick={() => setCut((c) => (c?.axis === a ? null : { axis: a, at: 0.5 }))}
                >
                  {a === "x" ? "Cut X" : a.toUpperCase()}
                </button>
              ))}
            </div>
            {busy && <span className="busy">building…</span>}
          </div>
          {cut && (
            <div className="cut-bar">
              <input
                type="range"
                min={0}
                max={1}
                step={0.001}
                value={cut.at}
                aria-label="Where to cut"
                onChange={(e) => setCut({ axis: cut.axis, at: Number(e.target.value) })}
              />
              <span>
                {cut.axis.toUpperCase()} {cutMm.toFixed(1)} mm
                {cut.axis === "z" && viewMode === "plate" ? ` · layer ${Math.max(1, Math.ceil(cutMm / 0.2))}` : ""}
              </span>
            </div>
          )}
          <Viewer
            bodies={meshes}
            buildVolume={bv}
            plates={viewMode === "plate" ? plates : []}
            highlight={highlight}
            selection={pick}
            pickMode={pickMode}
            colorMode={colorMode}
            maxOverhang={maxOverhang}
            cut={cut}
            onCutAt={setCutMm}
            onPick={setPick}
            frameKey={`${path}|${viewMode}`}
          />
          {!(result && !result.ok) && (
            <span className="drop-hint">Drop an STL, 3MF or STEP file here to remix it</span>
          )}
          {result && !result.ok && (
            <div className="error-banner">
              <b>{result.error.kind} error{result.error.line ? ` on line ${result.error.line}` : ""}:</b>{" "}
              {result.error.message}
              {result.error.hint && <div className="hint">{result.error.hint}</div>}
            </div>
          )}
        </section>

        <aside>
          {blocked && (
            <div className="card blocked">
              <h3>Not sent to the slicer</h3>
              <p>The print checks found something that won't print. Fix it, or open it anyway.</p>
              <pre>{blocked}</pre>
              <div className="row">
                <button onClick={() => openInSlicer(true)} disabled={sending}>Open anyway</button>
                <button onClick={() => setBlocked("")}>Close</button>
              </div>
            </div>
          )}

          {sel && (
            <div className="card selection">
              <h3>
                Selected {sel.kind} <small>{sel.type}{sel.area ? ` · ${sel.area} mm²` : ""}{sel.length ? ` · ${sel.length} mm` : ""}</small>
              </h3>
              <code>{sel.selector}</code>
              <div className="row">
                <button onClick={() => navigator.clipboard.writeText(sel.selector)}>Copy</button>
                <button onClick={() => insert(sel.selector)}>Insert</button>
                {sel.kind === "edge" && (
                  <>
                    <button className="primary" onClick={() => insert(`${sel.var} = fillet(${sel.selector}, 2)`, true)}>
                      Fillet
                    </button>
                    <button onClick={() => insert(`${sel.var} = chamfer(${sel.selector}, 1)`, true)}>Chamfer</button>
                  </>
                )}
                {sel.kind === "face" && sel.hole && (
                  <button onClick={() => insert(`${sel.var} -= teardrop(${sel.selector})`, true)}>
                    Teardrop
                  </button>
                )}
                {sel.kind === "face" && sel.flat && (
                  <button
                    className="primary"
                    onClick={() => insert(`${sel.var} -= on(${sel.selector}) * hole(screw="M3", depth=6)`, true)}
                  >
                    Hole here
                  </button>
                )}
              </div>
              <p className="muted">Features go just above <i>return</i>, applied to <i>{sel.var}</i>.</p>
            </div>
          )}

          {calOpen && cal && (
            <div className="card cal">
              <h3>
                Fits <span className="muted">{cal.printer} · {cal.material} · {cal.nozzle} mm</span>
              </h3>
              <p className="muted">
                {cal.measured ? `Measured on ${cal.measured}.` : "These are the defaults. Measure your printer's real fits once:"}
              </p>
              <table className="fits">
                <tbody>
                  {Object.entries(cal.fits).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k.replace("_", " ")}</td>
                      <td>{v.toFixed(2)} mm</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <ol className="steps">
                <li>
                  Print the fit gauge{" "}
                  <button className="link" onClick={() => { setPath(`${cal.gauge_model}.py`); }}>
                    (open it)
                  </button>
                </li>
                <li>Try the peg in each hole. The numbers are the gap in hundredths of a mm.</li>
                <li>Pick the holes:</li>
              </ol>
              {(["press", "sliding", "loose"] as const).map((k) => (
                <label key={k} className="cal-row">
                  <span>
                    {k === "press" ? "First hole it goes into at all" : k === "sliding" ? "First it slides into smoothly" : "First where it wobbles"}
                  </span>
                  <select value={reading[k]} onChange={(e) => setReading((r) => ({ ...r, [k]: Number(e.target.value) }))}>
                    {cal.gauge_labels.map((n) => (
                      <option key={n} value={n}>{n}</option>
                    ))}
                  </select>
                </label>
              ))}
              <div className="row">
                <button className="primary" onClick={() => saveCal(false)}>Save my fits</button>
                {cal.measured && <button onClick={() => saveCal(true)}>Use defaults</button>}
                <button onClick={() => setCalOpen(false)}>Close</button>
              </div>
            </div>
          )}

          {traceImage && (
            <div className="card trace">
              <h3>{traceImage.endsWith("_scan.trace.png") ? "Rig scan" : "Photo trace"}</h3>
              <img
                src={`/files/${traceImage}?token=${encodeURIComponent((window as any).LAYERCAD_TOKEN ?? "")}&v=${saved.length}`}
                alt="The measured outlines on the photos"
              />
              {traceImage.endsWith("_scan.trace.png") ? (
                <p className="muted">
                  Check the green outline hugs the object in every photo and the height looks right. If not, retake:
                  object on the plain middle of the floor, phone snug in each dock, same zoom (1x) for all photos.
                </p>
              ) : (
                <p className="muted">
                  Check each green outline matches its object. If one is off, retake the photo: paper flat on a
                  darker table, objects a finger apart, soft light from above.
                </p>
              )}
            </div>
          )}

          {paramSpecs.length > 0 && (
            <div className="card">
              <h3>Parameters</h3>
              {paramSpecs.map((p) => (
                <ParamInput
                  key={p.name}
                  spec={p}
                  value={params[p.name] ?? values[p.name] ?? p.default}
                  onChange={(v) => setParams((s) => ({ ...s, [p.name]: v }))}
                />
              ))}
              {Object.keys(params).length > 0 && (
                <button className="link" onClick={() => setParams({})}>
                  Reset to defaults
                </button>
              )}
            </div>
          )}

          {result?.ok && (
            <div className="card">
              <h3>
                Print checks <span className={`verdict ${result.checks.verdict}`}>{result.checks.verdict}</span>
              </h3>
              <div className="slice-line">
                {slice ? (
                  <span title={slice.summary}>
                    {fmtTime(slice.time_s)} · {Math.round(slice.weight_g)} g
                    {slice.cost ? ` · $${slice.cost.toFixed(2)}` : ""}
                    {slice.support_g > 0.05 ? ` · ${slice.support_g.toFixed(1)} g supports` : ""}
                  </span>
                ) : (
                  <button className="link" disabled={slicing} onClick={runSlice}
                          title="Slice it with a real slicer for print time, filament and cost">
                    {slicing ? "Slicing…" : "Print time & filament"}
                  </button>
                )}
              </div>
              {result.has_loads && (
                <div className="slice-line">
                  {strength ? (
                    strength.bodies.map((b) => (
                      <div key={b.body} className="strength" title={strength.summary}>
                        <div className={`finding ${b.factor >= 3 ? "info" : b.factor >= 2 ? "warning" : "error"}`}>
                          <b>{b.body}</b> holds about {b.breaks_kg.toFixed(b.breaks_kg < 10 ? 1 : 0)} kg before
                          breaking: {b.factor.toFixed(1)}× its {b.load_kg.toFixed(1)} kg load ({b.verdict}).
                        </div>
                        {b.png_base64 && <img src={`data:image/png;base64,${b.png_base64}`} alt="Where it is stressed" />}
                      </div>
                    ))
                  ) : (
                    <button className="link" disabled={testing} onClick={runStrength}
                            title="Simulate it under the load the model declares (an estimate)">
                      {testing ? "Simulating…" : "Will it hold?"}
                    </button>
                  )}
                </div>
              )}
              <div className={`support-badge ${result.checks.supports.needed ? "need" : "ok"}`}>
                {result.checks.supports.needed
                  ? `Needs supports under ${Math.round(result.checks.supports.area_mm2)} mm²`
                  : "✓ Prints without supports"}
                {(result.checks.supports.needed ||
                  result.checks.findings.some((f) => f.check === "layer_strength")) && (
                  <button className="primary" disabled={planBusy} onClick={makeSupportFree}>
                    {planBusy
                      ? "Working…"
                      : result.checks.supports.needed
                        ? "Make support-free"
                        : "Fix orientation"}
                  </button>
                )}
              </div>
          {plan && (
            <div className="plan" ref={planRef}>
              <h4>{plan.before_area_mm2 > 0.5 ? "Make support-free" : "Fix orientation"}</h4>
              {plan.before_area_mm2 > 0.5 && (
                <p>
                  Support needed: <b>{Math.round(plan.before_area_mm2)} mm²</b> →{" "}
                  <b>{Math.round(plan.after_area_mm2)} mm²</b>
                </p>
              )}
              {plan.orientations
                .filter((o) => o.improved)
                .map((o) => (
                  <div key={o.group} className="fix">
                    <b>Lay it differently</b>
                    {o.for_strength ? " so the load runs along the layers (much stronger)" : ""}: rotate (
                    {o.rotation.join(", ")})
                    {plan.orientations.length > 1 ? ` (${o.group})` : ""}. The design doesn't change.
                  </div>
                ))}
              {plan.fixes.map((f, i) => (
                <div key={i} className={`fix ${f.code ? "" : "advice"}`}>
                  <b>{f.kind.replace("_", " ")}</b>: {f.description}
                  {f.code && <code>{f.code}</code>}
                </div>
              ))}
              {!plan.code && plan.before_area_mm2 > 0 && (
                <p className="muted">No automatic change found; see the advice above.</p>
              )}
              <div className="row">
                {plan.code && (
                  <button
                    className="primary"
                    onClick={() => {
                      setCode(plan.code!);
                      setPlan(null);
                      flash("Changes added to the editor. Save to keep them.");
                    }}
                  >
                    Apply changes
                  </button>
                )}
                <button onClick={() => setPlan(null)}>Dismiss</button>
              </div>
            </div>
          )}

              {result.warnings.map((w, i) => (
                <div key={`w${i}`} className="finding warning">
                  {w}
                </div>
              ))}
              {result.checks.findings.length === 0 && result.warnings.length === 0 && (
                <p className="muted">Nothing found.</p>
              )}
              {result.checks.findings.map((f, i) => (
                <div
                  key={i}
                  className={`finding ${f.severity} ${focusFinding === f ? "focus" : ""}`}
                  onMouseEnter={() => setFocusFinding(f)}
                  onMouseLeave={() => setFocusFinding(null)}
                >
                  <div>
                    <b>{f.body}</b> {f.message}
                  </div>
                  {f.hint && <div className="hint">{f.hint}</div>}
                </div>
              ))}
            </div>
          )}

          {result?.ok && (
            <div className="card">
              <h3>Bodies</h3>
              {result.bodies.map((b) => (
                <div key={b.name} className="body-row">
                  <span className="swatch" style={{ background: b.color }} />
                  <span>{b.name}</span>
                  <span className="muted">
                    F{b.filament} · {b.size_mm.map((x) => x.toFixed(1)).join("×")} mm
                  </span>
                </div>
              ))}
              {Object.entries(result.orientation)
                .filter(([, r]) => r.some((v) => v !== 0))
                .map(([g, r]) => (
                  <p key={g} className="muted">
                    Printed rotated ({r.join(", ")}){Object.keys(result.orientation).length > 1 ? ` — ${g}` : ""}
                  </p>
                ))}
              <p className="muted">Print settings: {result.print_settings.summary}</p>
              <p className="muted">Built in {result.build_seconds.toFixed(2)} s</p>
            </div>
          )}
        </aside>
      </main>
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}

function pathMatches(a: string, b: string) {
  return !!a && !!b && (a === b || a.endsWith("/" + b) || b.endsWith("/" + a));
}

function ParamInput({ spec, value, onChange }: { spec: ParamSpec; value: unknown; onChange: (v: unknown) => void }) {
  if (spec.kind === "bool")
    return (
      <label className="param">
        <span>{spec.label}</span>
        <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
      </label>
    );
  if (spec.kind === "choice")
    return (
      <label className="param">
        <span>{spec.label}</span>
        <select value={String(value)} onChange={(e) => onChange(spec.options!.find((o) => String(o) === e.target.value))}>
          {spec.options!.map((o) => (
            <option key={String(o)}>{String(o)}</option>
          ))}
        </select>
      </label>
    );
  if (spec.kind === "number") {
    const step = spec.step ?? (spec.max != null && spec.min != null && spec.max - spec.min <= 10 ? 0.1 : 1);
    return (
      <label className="param" title={spec.help ?? ""}>
        <span>
          {spec.label} <b>{String(value)}</b> {spec.unit}
        </span>
        {spec.min != null && spec.max != null ? (
          <input
            type="range"
            min={spec.min}
            max={spec.max}
            step={step}
            value={Number(value)}
            onChange={(e) => onChange(Number(e.target.value))}
          />
        ) : (
          <input type="number" value={Number(value)} onChange={(e) => onChange(Number(e.target.value))} />
        )}
      </label>
    );
  }
  return (
    <label className="param">
      <span>{spec.label}</span>
      <input value={String(value)} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

// Client for the LayerCAD engine's WebSocket API (the same API the AI uses via MCP).

declare global {
  interface Window {
    LAYERCAD_TOKEN?: string;
  }
}

export type ParamSpec = {
  name: string;
  kind: "number" | "bool" | "choice" | "text";
  default: unknown;
  min: number | null;
  max: number | null;
  step: number | null;
  options: unknown[] | null;
  unit: string | null;
  label: string;
  help: string | null;
};

export type BodyInfo = {
  name: string;
  color: string;
  filament: number;
  role: string;
  group: string;
  volume_mm3: number;
  size_mm: number[];
};

export type Finding = {
  check: string;
  severity: "error" | "warning" | "info";
  body: string;
  message: string;
  value: number | null;
  limit: number | null;
  faces: number[];
  hint: string | null;
};

export type Supports = { needed: boolean; area_mm2: number; faces: number[]; bodies: string[] };

export type SupportFix = {
  body: string;
  face: number;
  kind: "teardrop" | "gusset" | "bottom_fillet" | "manual";
  description: string;
  code: string | null;
};

export type SupportPlan = {
  before_area_mm2: number;
  after_area_mm2: number;
  orientations: { group: string; rotation: number[]; before_mm2: number; after_mm2: number; improved: boolean; for_strength?: boolean }[];
  fixes: SupportFix[];
  code: string | null;
  summary: string;
};

export type Strength = {
  bodies: { body: string; verdict: string; factor: number; breaks_kg: number; load_kg: number; png_base64?: string }[];
  summary: string;
};

export type ModelErrorInfo = {
  kind: string;
  message: string;
  line: number | null;
  hint: string | null;
  trace: string[];
};

export type BuildResult =
  | { ok: false; error: ModelErrorInfo; summary: string }
  | {
      ok: true;
      params: ParamSpec[];
      values: Record<string, unknown>;
      bodies: BodyInfo[];
      warnings: string[];
      logs: string;
      build_seconds: number;
      checks: { verdict: string; findings: Finding[]; supports: Supports };
      orientation: Record<string, number[]>;
      has_loads?: boolean;
      print_settings: { summary: string };
      summary: string;
    };

export type MeshBody = {
  name: string;
  color: string;
  filament: number;
  role: string;
  positions: string;
  indices: string;
  face_ids: string;
  edges: string[];
};

export type ModelRef = {
  path: string;
  code?: string;
  params?: Record<string, unknown>;
  printer?: string;
  material?: string;
  support_free?: boolean;
};

export type EngineEvent =
  | { event: "file_changed"; path: string; by?: string }
  | { event: "focus"; model: ModelRef; by?: string };

type Pending = { resolve: (v: any) => void; reject: (e: Error) => void };

export class Engine {
  private ws: WebSocket | null = null;
  private nextId = 1;
  private pending = new Map<number, Pending>();
  private queue: string[] = [];
  private listeners = new Set<(e: EngineEvent) => void>();
  private statusListeners = new Set<(up: boolean) => void>();
  connected = false;

  constructor() {
    this.connect();
  }

  private connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const token = encodeURIComponent(window.LAYERCAD_TOKEN ?? "");
    const ws = new WebSocket(`${proto}://${location.host}/ws?token=${token}&client=app`);
    this.ws = ws;
    let opened = false;
    ws.onopen = () => {
      opened = true;
      this.setConnected(true);
      for (const m of this.queue.splice(0)) ws.send(m);
    };
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if ("event" in msg) {
        this.listeners.forEach((l) => l(msg));
        return;
      }
      const p = this.pending.get(msg.id);
      if (!p) return;
      this.pending.delete(msg.id);
      if (msg.error) p.reject(new Error(msg.error.message));
      else p.resolve(msg.result);
    };
    ws.onclose = () => {
      this.setConnected(false);
      this.pending.forEach((p) => p.reject(new Error("engine disconnected")));
      this.pending.clear();
      // Refused although the engine is up: this page has an old session token (the engine
      // was restarted). Reload to get the new one.
      if (!opened) {
        fetch("/health", { cache: "no-store" })
          .then((r) => {
            const last = Number(sessionStorage.getItem("layercad-reload") ?? 0);
            if (r.ok && Date.now() - last > 30000) {  // at most once per 30 s: no loops
              sessionStorage.setItem("layercad-reload", String(Date.now()));
              location.reload();
            }
          })
          .catch(() => {});
      }
      setTimeout(() => this.connect(), 1000);
    };
  }

  private setConnected(up: boolean) {
    this.connected = up;
    this.statusListeners.forEach((l) => l(up));
  }

  call<T = any>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    const id = this.nextId++;
    const msg = JSON.stringify({ id, method, params });
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(msg);
      else this.queue.push(msg);
    });
  }

  on(l: (e: EngineEvent) => void) {
    this.listeners.add(l);
    return () => {
      this.listeners.delete(l);
    };
  }

  onStatus(l: (up: boolean) => void) {
    this.statusListeners.add(l);
    l(this.connected); // the socket may have opened before this listener was added
    return () => {
      this.statusListeners.delete(l);
    };
  }
}

export const engine = new Engine();

export function decode<T extends Float32Array | Uint32Array>(
  b64: string,
  Kind: { new (buf: ArrayBuffer): T },
): T {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Kind(bytes.buffer);
}

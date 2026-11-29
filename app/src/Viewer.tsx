import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { decode, type MeshBody } from "./engine";

export type Pick = { body: string; kind: "face" | "edge"; index: number } | null;
export type ColorMode = "body" | "overhang";

type Props = {
  bodies: MeshBody[];
  buildVolume: [number, number, number];
  plates?: [number, number][]; // print-plate view: lower-left corner of each plate
  highlight: Record<string, number[]>; // body -> faces flagged by checks
  selection: Pick;
  pickMode: "face" | "edge";
  colorMode: ColorMode;
  maxOverhang: number;
  onPick: (p: Pick) => void;
  frameKey: string; // re-fit the camera when this changes (a different model)
};

type BodyObj = {
  name: string;
  mesh: THREE.Mesh;
  faceIds: Uint32Array;
  edges: THREE.Line[];
  base: THREE.Color;
};

const FLAG = new THREE.Color("#F08C1E");
const SELECT = new THREE.Color("#4FC3F7");

export function Viewer(props: Props) {
  const host = useRef<HTMLDivElement>(null);
  const three = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    controls: OrbitControls;
    model: THREE.Group;
    bed: THREE.Group;
    bodies: BodyObj[];
    framed: boolean;
  } | null>(null);
  const latest = useRef(props);
  latest.current = props;

  // --- one-time setup ------------------------------------------------------------------
  useEffect(() => {
    const el = host.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#1d1f24");
    const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 5000);
    camera.up.set(0, 0, 1);
    camera.position.set(160, -200, 150);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    scene.add(new THREE.HemisphereLight("#ffffff", "#40444c", 1.6));
    const sun = new THREE.DirectionalLight("#ffffff", 1.6);
    sun.position.set(1, -1.4, 2);
    camera.add(sun);
    scene.add(camera);
    const model = new THREE.Group();
    const bed = new THREE.Group();
    scene.add(model, bed);
    three.current = { renderer, scene, camera, controls, model, bed, bodies: [], framed: false };

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = el;
      renderer.setSize(w, h);
      camera.aspect = w / Math.max(h, 1);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();

    // app_snapshot (MCP): a PNG of exactly what the 3D view shows, drawn fresh so it works
    // even while the window is in the background.
    (window as any).__layercadCapture = (): string => {
      controls.update();
      renderer.render(scene, camera);
      return renderer.domElement.toDataURL("image/png");
    };

    let raf = 0;
    const loop = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();

    // Click (not drag) picks a face or edge.
    let down: { x: number; y: number } | null = null;
    const onDown = (e: PointerEvent) => (down = { x: e.clientX, y: e.clientY });
    const onUp = (e: PointerEvent) => {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
      const r = renderer.domElement.getBoundingClientRect();
      const ndc = new THREE.Vector2(
        ((e.clientX - r.left) / r.width) * 2 - 1,
        -((e.clientY - r.top) / r.height) * 2 + 1,
      );
      latest.current.onPick(pick(ndc));
    };
    const pick = (ndc: THREE.Vector2): Pick => {
      const t = three.current!;
      const ray = new THREE.Raycaster();
      ray.setFromCamera(ndc, camera);
      if (latest.current.pickMode === "edge") {
        const dist = camera.position.distanceTo(controls.target);
        ray.params.Line = { threshold: dist * 0.006 };
        const lines = t.bodies.flatMap((b) => b.edges);
        const hit = ray.intersectObjects(lines, false)[0];
        if (!hit) return null;
        const { body, index } = hit.object.userData as { body: string; index: number };
        return { body, kind: "edge", index };
      }
      const hit = ray.intersectObjects(t.bodies.map((b) => b.mesh), false)[0];
      if (!hit || hit.faceIndex == null) return null;
      const b = t.bodies.find((x) => x.mesh === hit.object)!;
      return { body: b.name, kind: "face", index: b.faceIds[hit.faceIndex] };
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.dispose();
      el.removeChild(renderer.domElement);
    };
  }, []);

  // --- rebuild geometry when meshes change ------------------------------------------
  useEffect(() => {
    const t = three.current!;
    t.model.clear();
    t.bodies = [];
    for (const b of props.bodies) {
      const pos = decode(b.positions, Float32Array);
      const idx = decode(b.indices, Uint32Array);
      const faceIds = decode(b.face_ids, Uint32Array);
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      g.setIndex(new THREE.BufferAttribute(idx, 1));
      g.computeVertexNormals();
      g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(pos.length), 3));
      const ghost = b.role !== "part";
      const mat = new THREE.MeshStandardMaterial({
        vertexColors: true,
        roughness: 0.55,
        metalness: 0.05,
        polygonOffset: true,
        polygonOffsetFactor: 1,
        polygonOffsetUnits: 1,
        transparent: ghost,
        opacity: ghost ? 0.35 : 1,
      });
      const mesh = new THREE.Mesh(g, mat);
      t.model.add(mesh);
      const edges = b.edges.map((e, i) => {
        const pts = decode(e, Float32Array);
        const eg = new THREE.BufferGeometry();
        eg.setAttribute("position", new THREE.BufferAttribute(pts, 3));
        const line = new THREE.Line(eg, new THREE.LineBasicMaterial({ color: "#15161a" }));
        line.userData = { body: b.name, index: i };
        t.model.add(line);
        return line;
      });
      t.bodies.push({ name: b.name, mesh, faceIds, edges, base: new THREE.Color(b.color) });
    }
    updateBed();
    paint();
    if (!t.framed && props.bodies.length) {
      frame();
      t.framed = true;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.bodies]);

  useEffect(() => {
    if (three.current) three.current.framed = false;
  }, [props.frameKey]);

  useEffect(() => {
    paint();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.highlight, props.selection, props.colorMode, props.maxOverhang]);

  useEffect(() => {
    updateBed();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.buildVolume, props.plates]);

  function modelBox(): THREE.Box3 {
    return new THREE.Box3().setFromObject(three.current!.model);
  }

  function makeBed(bx: number, by: number) {
    const g = new THREE.Group();
    const plate = new THREE.Mesh(
      new THREE.PlaneGeometry(bx, by),
      new THREE.MeshStandardMaterial({ color: "#2a2d33", roughness: 0.9 }),
    );
    const grid = new THREE.GridHelper(Math.max(bx, by), Math.max(bx, by) / 10, "#3d414a", "#33363d");
    grid.rotation.x = Math.PI / 2;
    grid.position.z = 0.02;
    const outline = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.PlaneGeometry(bx, by)),
      new THREE.LineBasicMaterial({ color: "#5b616d" }),
    );
    g.add(plate, grid, outline);
    return g;
  }

  function updateBed() {
    const t = three.current!;
    t.bed.clear();
    const [bx, by] = props.buildVolume;
    if (props.plates && props.plates.length) {
      // one bed per plate, where the 3MF puts them
      for (const [x, y] of props.plates) {
        const b = makeBed(bx, by);
        b.position.set(x + bx / 2, y + by / 2, 0);
        t.bed.add(b);
      }
      t.bed.position.set(0, 0, -0.05);
      return;
    }
    const box = modelBox();
    const c = box.isEmpty() ? new THREE.Vector3() : box.getCenter(new THREE.Vector3());
    const z = box.isEmpty() ? 0 : box.min.z;
    const plate = new THREE.Mesh(
      new THREE.PlaneGeometry(bx, by),
      new THREE.MeshStandardMaterial({ color: "#2a2d33", roughness: 0.9 }),
    );
    const grid = new THREE.GridHelper(Math.max(bx, by), Math.max(bx, by) / 10, "#3d414a", "#33363d");
    grid.rotation.x = Math.PI / 2;
    grid.position.z = 0.02;
    const outline = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.PlaneGeometry(bx, by)),
      new THREE.LineBasicMaterial({ color: "#5b616d" }),
    );
    t.bed.add(plate, grid, outline);
    t.bed.position.set(c.x, c.y, z - 0.05);
  }

  function frame() {
    const t = three.current!;
    const box = modelBox();
    if (box.isEmpty()) return;
    const c = box.getCenter(new THREE.Vector3());
    const r = box.getSize(new THREE.Vector3()).length() / 2;
    t.controls.target.copy(c);
    const dir = new THREE.Vector3(0.8, -1, 0.75).normalize();
    // Fit the bounding sphere in the narrower of the two fields of view.
    const vfov = (t.camera.fov * Math.PI) / 180;
    const hfov = 2 * Math.atan(Math.tan(vfov / 2) * t.camera.aspect);
    const dist = (r / Math.sin(Math.min(vfov, hfov) / 2)) * 1.15;
    t.camera.position.copy(c).addScaledVector(dir, dist);
    t.camera.near = r / 100;
    t.camera.far = r * 100;
    t.camera.updateProjectionMatrix();
  }

  function paint() {
    const t = three.current;
    if (!t) return;
    const { highlight, selection, colorMode, maxOverhang } = latest.current;
    const minNz = -Math.sin((maxOverhang * Math.PI) / 180);
    const bedZ = modelBox().min.z;
    for (const b of t.bodies) {
      const g = b.mesh.geometry;
      const col = g.getAttribute("color") as THREE.BufferAttribute;
      const pos = g.getAttribute("position") as THREE.BufferAttribute;
      const idx = g.getIndex()!;
      const flagged = new Set(highlight[b.name] ?? []);
      const sel = selection?.body === b.name && selection.kind === "face" ? selection.index : -1;
      const a = new THREE.Vector3(), bb = new THREE.Vector3(), cc = new THREE.Vector3();
      for (let tri = 0; tri < idx.count / 3; tri++) {
        const fid = b.faceIds[tri];
        let c = b.base;
        if (colorMode === "overhang") {
          const i0 = idx.getX(tri * 3), i1 = idx.getX(tri * 3 + 1), i2 = idx.getX(tri * 3 + 2);
          a.fromBufferAttribute(pos, i0);
          bb.fromBufferAttribute(pos, i1);
          cc.fromBufferAttribute(pos, i2);
          const n = bb.clone().sub(a).cross(cc.clone().sub(a)).normalize();
          const onBed = Math.max(a.z, bb.z, cc.z) - bedZ < 0.05;
          c = n.z < minNz && !onBed ? FLAG : new THREE.Color("#9aa3ad");
        } else if (flagged.has(fid)) c = FLAG;
        if (fid === sel) c = SELECT;
        for (let k = 0; k < 3; k++) {
          const v = idx.getX(tri * 3 + k);
          col.setXYZ(v, c.r, c.g, c.b);
        }
      }
      col.needsUpdate = true;
      b.edges.forEach((l, i) => {
        const on = selection?.kind === "edge" && selection.body === b.name && selection.index === i;
        (l.material as THREE.LineBasicMaterial).color.set(on ? SELECT : "#15161a");
      });
    }
  }

  return (
    <div className="viewer" ref={host}>
      <button className="frame-btn" onClick={frame} title="Fit model in view">
        Fit
      </button>
    </div>
  );
}

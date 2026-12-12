// The Jarvis section: a full-screen holographic HUD. A strip of the month's days on top; the core in
// the middle with diagnostic wings and the time on its outer ring; date, gauges and the conversation
// on the left; system, modules and the queue on the right; a dock of round buttons at the bottom.
// The whole HUD scales to fill the window (up to 5120 x 1440 and beyond); super-wide screens get
// four columns instead of three. The microphone is Nebula's own (Mute / Unmute), not Windows'.
import "@fontsource-variable/orbitron";
import "@fontsource/rajdhani/500.css";
import "@fontsource/rajdhani/600.css";
import "@fontsource/rajdhani/700.css";
import "./jarvis.css";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { AlarmClock, AppWindow, ArrowDown, ArrowUp, Bell, ChevronDown, Flag, FolderPlus, House, ListEnd, LoaderCircle, Lock, Maximize, Mic, MicOff, Minimize, Pause, Play, Plug, RotateCcw, Settings as Gear, SkipBack, SkipForward, Square, Timer as TimerIcon, Volume1, Volume2, VolumeX, X, Zap, Activity } from "lucide-react";
import { describe, live, type Brain, type Item, type Step, type View } from "../model";
import { Menu, Switch } from "./primitives";
import { agentItems, type Agent } from "./options";
import { say } from "../jarvis";
import { Dust, Sphere } from "./Sphere";
import type { MicState } from "../App";
import { S } from "../strings";
import { addTimer, cancelTimer, clock, parseTimer, useTimers } from "../timers";
import { sfx, sfxOn, setSfx } from "./sfx";

const T = S.settings;
const J = S.jv;
type Routine = { name: string; task: string; at: string };
type Phone = { on: boolean; url?: string | null; code?: string | null };
type Stats = {
  cpu: number | null; mem: { pct: number; used: number; total: number } | null; disk?: { pct: number; free: number; total: number } | null; up?: number;
  net?: { down: number; up: number } | null; bat?: { pct: number; charging: boolean; saver?: boolean; left?: number | null } | null; procs?: number | null;
};
type Tab = "routines" | "timers" | "memory" | "knowledge" | "phone" | "voice";
type Fit = { z: number; layout: "wide" | "std" | "compact" };
const HIST = 24;
/** HUD colours: the whole HUD turned round the colour wheel from its blue. */
const HUES = [["blue", 0], ["crimson", 150], ["gold", 195], ["emerald", -70], ["violet", 60], ["ice", -18]] as const;
type Hue = (typeof HUES)[number][0];
const savedHue = (): Hue => { try { const h = localStorage.getItem("nebula.hue"); return (HUES.find(([n]) => n === h)?.[0] ?? "blue"); } catch { return "blue"; } };
/** Lines of hex running up the screen's edges, made once. */
const STREAM = Array.from({ length: 60 }, () => Array.from({ length: 4 }, () => Math.floor(Math.random() * 65536).toString(16).toUpperCase().padStart(4, "0")).join(" ")).join("\n");

/** Polar helpers for the core's SVG: angles in degrees, 0 = right, 90 = down. */
const pt = (r: number, a: number) => [r * Math.cos((a * Math.PI) / 180), r * Math.sin((a * Math.PI) / 180)].map((v) => v.toFixed(1)).join(",");
const arc = (r: number, a0: number, a1: number) => `M${pt(r, a0)} A${r},${r} 0 ${Math.abs(a1 - a0) > 180 ? 1 : 0} ${a1 > a0 ? 1 : 0} ${pt(r, a1)}`;
const sector = (r0: number, r1: number, a0: number, a1: number) => `${arc(r1, a0, a1)} L${pt(r0, a1)} ${arc(r0, a1, a0).replace(/^M[^A]+/, "")} Z`;

/** The HUD area's size → how much to scale the HUD and which layout fits. */
export function fit(w: number, h: number): Fit {
  const z = Math.min(2.6, Math.max(0.8, Math.min(w / 1480, h / 860)));
  const ew = w / z;
  return { z: Math.round(z * 100) / 100, layout: ew >= 2300 ? "wide" : ew >= 1240 ? "std" : "compact" };
}

/** A panel; its title folds it away and back. */
function Panel({ n, title, children, className = "", aside }: { n: number; title: string; children: ReactNode; className?: string; aside?: ReactNode }) {
  const [open, setOpen] = useState(true);
  return (
    <section className={`jv-panel ${className} ${open ? "" : "shut"}`} aria-label={title} style={{ "--i": n } as CSSProperties}>
      <i className="jv-trace" aria-hidden />
      <header className="jv-panel-head">
        <h2><button type="button" className="jv-fold" aria-expanded={open} onClick={() => setOpen(!open)} title={open ? J.fold : J.unfold}>{title}<ChevronDown size={13} aria-hidden /></button></h2>
        {aside}<span className="jv-idx" aria-hidden>{String(n).padStart(2, "0")}</span>
      </header>
      {open && children}
    </section>
  );
}

/** A round gauge: a ticked ring, an arc for the value, the number in the middle. */
/** A number that glides to each new value instead of jumping. */
function useTween(v: number | null, ms = 800) {
  const [x, setX] = useState(v ?? 0);
  const from = useRef(v ?? 0);
  useEffect(() => {
    if (v == null) return;
    const a = from.current, t0 = performance.now();
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min(1, (t - t0) / ms), cur = a + (v - a) * (1 - Math.pow(1 - k, 3));
      from.current = cur; setX(cur);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [v]);
  return v == null ? null : Math.round(x);
}

function Gauge({ label, pct: real }: { label: string; pct: number | null }) {
  const pct = useTween(real);
  const c = 2 * Math.PI * 40, v = Math.max(0, Math.min(100, pct ?? 0));
  return (
    <div className="jv-gauge" role="meter" aria-label={label} aria-valuenow={v} aria-valuemin={0} aria-valuemax={100}>
      <svg viewBox="-55 -55 110 110" aria-hidden>
        <circle r="50" className="g-tick" />
        <circle r="40" className="g-track" />
        <circle r="40" className="g-val" strokeDasharray={`${(v / 100) * c} ${c}`} transform="rotate(-90)" />
        <circle r="31" className="g-in" />
      </svg>
      <b>{pct == null ? "—" : `${pct}%`}</b>
      <span>{label}</span>
    </div>
  );
}

/** A label, a value and a thin bar, like the readouts on a dashboard. */
function Bar({ label, pct, value }: { label: string; pct: number | null; value: string }) {
  return (
    <div className="jv-meter">
      <div className="jv-meter-row"><span>{label}</span><b>{value}</b></div>
      <div className="jv-bar" aria-hidden><i style={{ width: `${pct ?? 0}%` }} /></div>
    </div>
  );
}

/** The date: a ring of 60 second ticks (the current one lit), the month and the day in the middle. */
function DateRing({ now }: { now: Date }) {
  const sec = now.getSeconds(), days = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  const c = 2 * Math.PI * 66, part = now.getDate() / days;
  return (
    <div className="jv-datering" aria-hidden>
      <svg viewBox="-90 -90 180 180">
        {Array.from({ length: 60 }, (_, i) => <line key={i} x1="0" y1={i % 5 ? -80 : -85} x2="0" y2="-74" className={i === sec ? "on" : i < sec ? "past" : ""} transform={`rotate(${i * 6})`} />)}
        <circle r="66" className="d-track" />
        <circle r="66" className="d-val" strokeDasharray={`${part * c} ${c}`} transform="rotate(-90)" />
        <circle r="58" className="d-in" />
      </svg>
      <span className="m">{now.toLocaleDateString([], { month: "long" })}</span>
      <b>{String(now.getDate()).padStart(2, "0")}</b>
    </div>
  );
}

/** The core: the arc reactor with the neural sphere, inside a wider frame of scales and two
 *  diagnostic wings (CPU and memory history), with the time riding the outer ring, two level
 *  ladders at the sides, and a hologram projector underneath casting the beam it floats in. */
function Hub({ mode, now, hist, stats, onTap }: { mode: string; now: Date; hist: { cpu: number[]; mem: number[] }; stats: Stats; onTap: () => void }) {
  const wing = (data: number[], a0: number, a1: number) => data.map((v, i) => {
    const a = a0 + ((a1 - a0) * (i + 0.5)) / HIST;
    return <path key={i} d={`M${pt(258, a)} L${pt(264 + (v / 100) * 60, a)}`} />;
  });
  const time = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  const ladder = (x: number, pct: number | null, label: string) => (
    <g className="f-ladder">
      {Array.from({ length: 21 }, (_, i) => <path key={i} d={`M${x},${-250 + i * 16} h${(i % 5 ? 10 : 18) * Math.sign(-x)}`} className={i % 5 ? "" : "major"} />)}
      <path className="f-ladder-fill" d={`M${x - 4 * Math.sign(x)},70 V${70 - ((pct ?? 0) / 100) * 320}`} />
      <path className="f-ladder-mark" d={`M${x + 24 * Math.sign(-x)},${70 - ((pct ?? 0) / 100) * 320} l${10 * Math.sign(-x)},-6 v12 z`} />
      <text x={x} y={-266} className="k" textAnchor="middle">{label}</text>
    </g>
  );
  return (
    <div className="jv-hub" aria-hidden>
      <div className="jv-hub-in" title={J.coreTip}>
        <Inflow mode={mode} />
        <svg className="jv-frame" viewBox="-480 -330 960 660">
          <defs>
            <linearGradient id="jv-beam" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#8fd0ff" stopOpacity="0.55" /><stop offset="0.6" stopColor="#3fa9ff" stopOpacity="0.16" /><stop offset="1" stopColor="#3fa9ff" stopOpacity="0" /></linearGradient>
            <radialGradient id="jv-pad"><stop offset="0" stopColor="#bfe6ff" stopOpacity="0.9" /><stop offset="0.35" stopColor="#3fa9ff" stopOpacity="0.45" /><stop offset="1" stopColor="#3fa9ff" stopOpacity="0" /></radialGradient>
            <path id="jv-time-path" d={arc(268, -160, -112)} />
            <path id="jv-wing-l" d={arc(346, 210, 146)} />
            <path id="jv-wing-r" d={arc(346, -32, 34)} />
          </defs>
          <path className="f-beam" d="M-70,300 L70,300 L230,-20 L-230,-20 Z" fill="url(#jv-beam)" />
          <g className="f-pad">
            <ellipse cx="0" cy="300" rx="230" ry="30" fill="url(#jv-pad)" className="glow" />
            <ellipse cx="0" cy="300" rx="215" ry="27" /><ellipse cx="0" cy="300" rx="165" ry="20" className="dash" /><ellipse cx="0" cy="300" rx="110" ry="13" /><ellipse cx="0" cy="300" rx="60" ry="7" className="hot" />
          </g>
          <circle r="214" className="f-ring seg" /><circle r="222" className="f-ring dots" />
          {[-120, -90, -60, -30].map((a) => { const [x, y] = pt(256, a).split(","); return <text key={a} x={x} y={y} className="f-deg" textAnchor="middle" transform={`rotate(${a + 90} ${x} ${y})`}>{String((a + 450) % 360).padStart(3, "0")}</text>; })}
          {ladder(-440, stats.cpu, J.load)}{ladder(440, stats.mem?.pct ?? null, J.ram)}
          <g className="f-scale">
            {Array.from({ length: 71 }, (_, i) => -160 + i * 2).map((a, i) => <path key={a} d={`M${pt(i % 5 ? 232 : 225, a)} L${pt(242, a)}`} className={i % 5 ? "" : "major"} />)}
          </g>
          <path className="f-north" d={`M${pt(266, -90)} L${pt(280, -93)} L${pt(280, -87)} Z`} />
          <text className="f-time"><textPath href="#jv-time-path">{time}</textPath></text>
          <path className="f-thin" d={arc(294, -100, -20)} />
          <path className="f-thin" d={arc(302, -150, -110)} />
          <path className="f-band" d={arc(250, 36, 144)} />
          <path className="f-thin dashed" d={arc(276, 40, 140)} />
          <path className="f-wing" d={sector(250, 334, 146, 210)} />
          <g className="f-bars">{wing(hist.cpu, 148, 208)}</g>
          <text className="f-label"><textPath href="#jv-wing-l" startOffset="50%" textAnchor="middle">{J.diagnostics}</textPath></text>
          <path className="f-wing" d={sector(250, 334, -32, 34)} />
          <g className="f-bars">{wing(hist.mem, -30, 32)}</g>
          <text className="f-label"><textPath href="#jv-wing-r" startOffset="50%" textAnchor="middle">{J.memoryStatus}</textPath></text>
          <path className="f-lead" d="M-356,150 L-300,150 L-286,132" /><path className="f-lead" d="M356,150 L300,150 L286,132" />
          {["M-356,150 L-300,150 L-286,132", "M356,150 L300,150 L286,132", "M-356,210 L-318,210 L-300,236", "M356,210 L318,210 L300,236"].map((d, i) => <circle key={i} r="3.5" className="f-pulse" style={{ offsetPath: `path("${d}")`, animationDelay: `${i * -0.45}s` } as CSSProperties} />)}
          <g className="f-box" transform="translate(-470,126)"><rect width="114" height="48" /><text x="10" y="17" className="k">{J.cpu}</text><text x="104" y="40" className="v">{stats.cpu == null ? "—" : `${stats.cpu}%`}</text></g>
          <g className="f-box" transform="translate(356,126)"><rect width="114" height="48" /><text x="10" y="17" className="k">{J.ram}</text><text x="104" y="40" className="v">{stats.mem ? `${stats.mem.pct}%` : "—"}</text></g>
          <path className="f-lead" d="M-356,210 L-318,210 L-300,236" /><path className="f-lead" d="M356,210 L318,210 L300,236" />
          <g className={`f-box ${stats.bat && stats.bat.pct <= 20 && !stats.bat.charging ? "low" : ""}`} transform="translate(-470,186)"><rect width="114" height="48" /><text x="10" y="17" className="k">{stats.bat?.charging ? `${J.battery} ⚡` : J.battery}</text><text x="104" y="40" className="v">{stats.bat ? `${stats.bat.pct}%` : "AC"}</text></g>
          <g className="f-box" transform="translate(356,186)"><rect width="114" height="48" /><text x="10" y="17" className="k">{J.net} ↓</text><text x="104" y="40" className="v sm">{stats.net ? J.rate(stats.net.down) : "—"}</text></g>
          <g className="f-orbit"><circle r="300" className="o-path" /><circle cx="300" r="5" className="o-sat" /><circle cx="-300" r="3" className="o-sat dim" /></g>
          <g className="f-orbit slow"><circle cy="-238" r="4" className="o-sat" /></g>
        </svg>
        <div className={`jv-core ${mode}`}>
          <div className="jv-sweep" />
          <span key={mode} className="jv-shock" />
          <svg viewBox="0 0 400 400">
            <defs><path id="jv-ring-path" d="M200,200 m-178,0 a178,178 0 1,1 356,0 a178,178 0 1,1 -356,0" /></defs>
            <g className="ring-text"><text><textPath href="#jv-ring-path" textLength="1110" lengthAdjust="spacing">{J.ring}</textPath></text></g>
            <g className="ring-ticks">
              {Array.from({ length: 72 }, (_, i) => <line key={i} x1="200" y1={i % 6 ? 36 : 28} x2="200" y2="44" className={i % 6 ? "" : "major"} transform={`rotate(${i * 5} 200 200)`} />)}
            </g>
            <circle className="ring arc" cx="200" cy="200" r="152" />
            <circle className="ring hi" cx="200" cy="200" r="142" />
            <circle className="ring dash" cx="200" cy="200" r="132" />
            <circle className="ring coil" cx="200" cy="200" r="114" />
            <circle className="ring coil-in" cx="200" cy="200" r="98" />
            <circle className="ring inner" cx="200" cy="200" r="90" />
            <g className="vring">{Array.from({ length: 72 }, (_, i) => <g key={i} transform={`rotate(${i * 5} 200 200)`}><line x1="200" y1="6" x2="200" y2="-14" style={{ "--d": `${-((i * 37) % 23) * 0.05}s` } as CSSProperties} /></g>)}</g>
          </svg>
          <Arcs mode={mode} />
          <Sphere mode={mode} onTap={onTap} />
        </div>
      </div>
    </div>
  );
}

/** The wordmark decodes out of random characters as the HUD powers up, then glitches now and then. */
function Wordmark() {
  const word = "NEBULA";
  const [t, setT] = useState(word);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const G = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&@";
    let f = 0, iv = 0;
    const go = window.setTimeout(() => {
      setBusy(true);
      iv = window.setInterval(() => {
        f++;
        setT(word.split("").map((c, k) => (k < f / 3 ? c : G[Math.floor(Math.random() * G.length)])).join(""));
        if (f >= word.length * 3) { clearInterval(iv); setT(word); setBusy(false); }
      }, 45);
    }, 1150);
    return () => { clearTimeout(go); clearInterval(iv); };
  }, []);
  return <h1 className={`jv-word ${busy ? "decoding" : ""}`} data-text={word} aria-label={word}><span aria-hidden>{t}</span></h1>;
}

/** 83456 ms → "01:23.4" (minutes past an hour keep counting). */
const fmtSw = (ms: number) => `${String(Math.floor(ms / 60000)).padStart(2, "0")}:${String(Math.floor((ms % 60000) / 1000)).padStart(2, "0")}.${Math.floor((ms % 1000) / 100)}`;

/** The ISO week number (weeks start on Monday; week 1 holds the year's first Thursday). */
function isoWeek(d: Date) {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7));
  return Math.ceil(((t.getTime() - Date.UTC(t.getUTCFullYear(), 0, 1)) / 864e5 + 1) / 7);
}

/** How long this screen has been open, ticking. */
function Session() {
  const [t0] = useState(Date.now());
  const [, tick] = useState(0);
  useEffect(() => { const i = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(i); }, []);
  const s = Math.floor((Date.now() - t0) / 1000);
  return <>{[Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((n) => String(n).padStart(2, "0")).join(":")}</>;
}

/** Frames per second the HUD is drawing at, measured. */
function Fps() {
  const [fps, setFps] = useState(0);
  useEffect(() => {
    let raf = 0, n = 0, t0 = performance.now();
    const loop = (t: number) => { n++; if (t - t0 >= 1000) { setFps(Math.round((n * 1000) / (t - t0))); n = 0; t0 = t; } raf = requestAnimationFrame(loop); };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <>{fps}</>;
}

/** Nebula's newest reply types itself out. */
function Typed({ text }: { text: string }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(text.length); return; }
    setN(0);
    const i = setInterval(() => setN((k) => { if (k >= text.length) { clearInterval(i); return k; } return k + 3; }), 16);
    return () => clearInterval(i);
  }, [text]);
  const done = n >= text.length;
  return <><span className="jv-sr">{text}</span><span aria-hidden>{text.slice(0, n)}{!done && <i className="jv-caret" />}</span></>;
}

/** Specks of data spiralling into the core: a trickle when idle, a flood while it works. */
function Inflow({ mode }: { mode: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  useEffect(() => {
    const cv = ref.current, g = cv?.getContext("2d");
    if (!cv || !g || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    type P = { a: number; r: number; v: number; w: number };
    const ps: P[] = [];
    const spawn = (p?: P): P => Object.assign(p ?? {} as P, { a: Math.random() * Math.PI * 2, r: 0.42 + Math.random() * 0.12, v: 0.0012 + Math.random() * 0.0018, w: 0.004 + Math.random() * 0.006 });
    let raf = 0, colour = "#3fa9ff", seen = 0;
    const loop = (t: number) => {
      raf = requestAnimationFrame(loop);
      if (t - seen > 1000) { seen = t; colour = getComputedStyle(cv).getPropertyValue("--mc").trim() || colour; }
      const m = modeRef.current, want = m === "thinking" ? 110 : m === "speaking" ? 80 : m === "listening" ? 60 : m === "asking" ? 40 : 24, fast = m === "thinking" ? 2.2 : m === "speaking" ? 1.6 : 1;
      while (ps.length < want) ps.push(spawn());
      if (ps.length > want) ps.length = want;
      const W = cv.clientWidth, H = cv.clientHeight;
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      const cx = W / 2, cy = H / 2, R = H; // radii are fractions of the height
      g.clearRect(0, 0, W, H);
      g.globalCompositeOperation = "lighter"; g.strokeStyle = colour; g.lineCap = "round";
      for (const p of ps) {
        const x0 = cx + Math.cos(p.a) * p.r * R, y0 = cy + Math.sin(p.a) * p.r * R;
        p.r -= p.v * fast * (1 + (0.5 - p.r)); p.a += p.w * fast;
        if (p.r < 0.13) { spawn(p); continue; }
        const x1 = cx + Math.cos(p.a) * p.r * R, y1 = cy + Math.sin(p.a) * p.r * R;
        g.globalAlpha = Math.min(1, (0.55 - p.r) * 3) * 0.9; g.lineWidth = 1.6;
        g.beginPath(); g.moveTo(x0 - (x1 - x0) * 4, y0 - (y1 - y0) * 4); g.lineTo(x1, y1); g.stroke();
      }
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <canvas ref={ref} className="jv-inflow" aria-hidden />;
}

/** Electric arcs crackling between the sphere and the coils: more of them, and quicker, the busier Nebula is. */
function Arcs({ mode }: { mode: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  useEffect(() => {
    const cv = ref.current, g = cv?.getContext("2d");
    if (!cv || !g || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0, last = 0, colour = "#3fa9ff", seen = 0;
    const draw = (t: number) => {
      raf = requestAnimationFrame(draw);
      if (t - last < 55) return; // about 18 frames a second is plenty for lightning
      last = t;
      if (t - seen > 1000) { seen = t; colour = getComputedStyle(cv).getPropertyValue("--mc").trim() || colour; }
      const m = modeRef.current, n = m === "speaking" ? 5 : m === "thinking" ? 3 : m === "listening" ? 2 : m === "asking" ? 2 : Math.random() < 0.15 ? 1 : 0;
      const w = (cv.width = cv.clientWidth), h = (cv.height = cv.clientHeight), c = w / 2, r0 = w * 0.25, r1 = w * 0.37;
      g.clearRect(0, 0, w, h);
      g.globalCompositeOperation = "lighter";
      g.strokeStyle = colour; g.shadowColor = colour; g.shadowBlur = 10; g.lineCap = "round";
      for (let k = 0; k < n; k++) {
        const a = Math.random() * Math.PI * 2, a2 = a + (Math.random() - 0.5) * 0.5;
        let pts: [number, number][] = [[c + Math.cos(a) * r0, c + Math.sin(a) * r0], [c + Math.cos(a2) * r1, c + Math.sin(a2) * r1]];
        for (let d = 0, off = (r1 - r0) * 0.5; d < 4; d++, off /= 2) { // midpoint displacement: a jagged bolt
          const next: [number, number][] = [pts[0]];
          for (let i = 1; i < pts.length; i++) {
            const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
            next.push([(x0 + x1) / 2 + (Math.random() - 0.5) * off, (y0 + y1) / 2 + (Math.random() - 0.5) * off], pts[i]);
          }
          pts = next;
        }
        g.beginPath(); pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
        g.globalAlpha = 0.55 + Math.random() * 0.45; g.strokeStyle = colour; g.shadowBlur = 14; g.lineWidth = 3 + Math.random() * 2; g.stroke();
        g.strokeStyle = "#ffffff"; g.shadowBlur = 4; g.lineWidth = 1; g.stroke(); // a white-hot core in the coloured glow
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <canvas ref={ref} className="jv-arcs" aria-hidden />;
}

/** A battery cell: ten segments, lit up to the charge, a bolt while charging. */
function Cell({ bat }: { bat: Stats["bat"] }) {
  const pct = bat?.pct ?? 100, lit = Math.ceil(pct / 10);
  return (
    <div className={`jv-cell ${!bat ? "ac" : bat.charging ? "charging" : pct <= 20 ? "low" : ""}`} role="meter" aria-label={J.battery} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <div className="jv-cell-body">{Array.from({ length: 10 }, (_, i) => <i key={i} className={i < lit ? "on" : ""} style={{ "--i": i } as CSSProperties} />)}</div>
      <span className="jv-cell-tip" />
      <b>{bat ? `${pct}%` : <Plug size={22} aria-label={J.noBattery} />}{bat?.charging && <Zap size={18} className="bolt" aria-hidden />}</b>
    </div>
  );
}

/** A turning globe of dots, for the network panel. */
function Globe() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current, g = cv?.getContext("2d");
    if (!cv || !g) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const pts: [number, number][] = [];
    for (let lat = -80; lat <= 80; lat += 10) { const n = Math.max(6, Math.round(36 * Math.cos((lat * Math.PI) / 180))); for (let i = 0; i < n; i++) pts.push([(lat * Math.PI) / 180, (i / n) * Math.PI * 2]); }
    let raf = 0, rot = 0, last = performance.now();
    const draw = (t: number) => {
      rot += ((t - last) / 1000) * 0.5; last = t;
      const w = (cv.width = cv.clientWidth * 2), h = (cv.height = cv.clientHeight * 2), r = Math.min(w, h) / 2 - 4, cx = w / 2, cy = h / 2;
      g.clearRect(0, 0, w, h);
      g.strokeStyle = "rgba(63,169,255,0.45)"; g.lineWidth = 2;
      g.beginPath(); g.arc(cx, cy, r, 0, Math.PI * 2); g.stroke();
      g.beginPath(); g.ellipse(cx, cy, r, r * 0.28, 0, 0, Math.PI * 2); g.stroke();
      for (const [la, lo] of pts) {
        const x = Math.cos(la) * Math.sin(lo + rot), z = Math.cos(la) * Math.cos(lo + rot), y = Math.sin(la);
        const ty = y * 0.96 - z * 0.27; // tilt toward the viewer
        g.fillStyle = z > 0 ? `rgba(166,220,255,${0.35 + z * 0.65})` : "rgba(63,169,255,0.12)";
        g.fillRect(cx + x * r - 1.5, cy - ty * r - 1.5, 3, 3);
      }
      if (!still) raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);
  return <canvas ref={ref} className="jv-globe" aria-hidden />;
}

/** Two thin history lines in one box: download (solid) and upload (dashed), scaled to the larger. */
function NetSpark({ down, up }: { down: number[]; up: number[] }) {
  const top = Math.max(1, ...down, ...up);
  const line = (d: number[]) => d.map((v, i) => `${(i / Math.max(1, d.length - 1)) * 100},${24 - (v / top) * 22}`).join(" ");
  return (
    <svg className="jv-spark net" viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden>
      {down.length > 1 && <><polygon points={`0,24 ${line(down)} 100,24`} /><polyline points={line(down)} /></>}
      {up.length > 1 && <polyline className="up" points={line(up)} />}
    </svg>
  );
}

function DockButton({ icon: Ic, label, on, onClick, disabled, kind = "" }: { icon: typeof Mic; label: string; on?: boolean; onClick: () => void; disabled?: boolean; kind?: string }) {
  return (
    <button type="button" className={`jv-dock-btn ${kind} ${on ? "on" : ""}`} onClick={onClick} disabled={disabled} aria-pressed={on} title={label}>
      <span className="r" aria-hidden><Ic size={26} strokeWidth={1.6} /></span>
      <small>{label}</small>
    </button>
  );
}

export function Jarvis({ agent, brain, view, queue, mic, full, inputRef, onMic, onFull, onNav, onStop, onAgent, onJarvis, onError, onLocal }: {
  agent: Agent; brain: Brain; view: View; queue: string[]; mic: MicState; full: boolean; inputRef: RefObject<HTMLInputElement | null>;
  onMic: () => void; onFull: () => void; onNav: (s: "home" | "settings") => void; onStop: () => void; onAgent: (a: Agent) => void; onJarvis: (on: boolean) => void; onError: (t: string) => void; onLocal: (text: string) => Promise<boolean>;
}) {
  const root = useRef<HTMLElement>(null);
  const [size, setSize] = useState<Fit>({ z: 1, layout: "std" });
  const [now, setNow] = useState(new Date());
  const [stats, setStats] = useState<Stats>({ cpu: null, mem: null });
  const [speaking, setSpeaking] = useState(false);
  const [hist, setHist] = useState<{ cpu: number[]; mem: number[]; down: number[]; up: number[] }>({ cpu: [], mem: [], down: [], up: [] });
  const [sounds, setSounds] = useState(sfxOn());
  const [timerText, setTimerText] = useState("");
  const timers = useTimers();
  const [hue, setHue] = useState<Hue>(savedHue);
  // the sidebar wears the HUD's colour too while this screen is open
  useEffect(() => {
    const app = root.current?.closest<HTMLElement>(".app");
    if (!app) return;
    app.style.setProperty("--hue", `${HUES.find(([n]) => n === hue)![1]}deg`); app.dataset.hue = hue;
    return () => { app.style.removeProperty("--hue"); delete app.dataset.hue; };
  }, [hue]);
  const pickHue = (h: Hue) => { setHue(h); try { localStorage.setItem("nebula.hue", h); } catch { /* private mode */ } };
  // the stopwatch: started at (ms), time banked before it, laps
  const [sw, setSw] = useState<{ at: number | null; banked: number; laps: number[] }>({ at: null, banked: 0, laps: [] });
  const swNow = () => sw.banked + (sw.at ? performance.now() - sw.at : 0);
  const [, tick] = useState(0);
  useEffect(() => { if (!sw.at) return; const i = setInterval(() => tick((n) => n + 1), 100); return () => clearInterval(i); }, [sw.at]);
  const media = (key: string) => invoke("media_key", { key }).catch(err);
  const [conf, setConf] = useState<{ jarvis: boolean; hud: boolean; dot: boolean; dotCalls: boolean; voice: string; geminiVoice: string; geminiKeySet: boolean; azureVoice: string; azureRegion: string; azureKeySet: boolean } | null>(null);
  const [gemKey, setGemKey] = useState("");
  const [azKey, setAzKey] = useState("");
  const [azRegion, setAzRegion] = useState("");
  const [voice, setVoice] = useState<"ready" | "missing" | "loading">("ready");
  const [tab, setTab] = useState<Tab>("routines");
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [draft, setDraft] = useState<Routine>({ name: "", task: "", at: "" });
  const [memory, setMemory] = useState<string[]>([]);
  const [fact, setFact] = useState("");
  const [folders, setFolders] = useState<string[]>([]);
  const [phone, setPhone] = useState<Phone>({ on: false });
  const [text, setText] = useState("");
  const err = (e: unknown) => onError(String(e));

  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setSize(fit(e.contentRect.width, e.contentRect.height)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    const poll = () => invoke<Stats>("system_stats").then((st) => {
      setStats(st);
      setHist((h) => ({ cpu: [...h.cpu, st.cpu ?? 0].slice(-HIST), mem: [...h.mem, st.mem?.pct ?? 0].slice(-HIST),
        down: st.net ? [...h.down, st.net.down].slice(-HIST) : h.down, up: st.net ? [...h.up, st.net.up].slice(-HIST) : h.up }));
    }).catch(() => {});
    poll();
    const p = setInterval(poll, 2000);
    invoke<{ jarvis: boolean; hud: boolean; dot: boolean; dotCalls: boolean; voice: string; geminiVoice: string; geminiKeySet: boolean; azureVoice: string; azureRegion: string; azureKeySet: boolean }>("get_settings").then((c) => { setConf({ jarvis: c.jarvis, hud: c.hud, dot: c.dot, dotCalls: c.dotCalls, voice: c.voice ?? "alan", geminiVoice: c.geminiVoice ?? "Charon", geminiKeySet: !!c.geminiKeySet, azureVoice: c.azureVoice ?? "en-GB-RyanNeural", azureRegion: c.azureRegion ?? "", azureKeySet: !!c.azureKeySet }); setAzRegion(c.azureRegion ?? ""); }).catch(err);
    invoke<"ready" | "missing">("voice_state").then(setVoice).catch(() => {});
    invoke<Routine[]>("get_routines").then(setRoutines).catch(() => {});
    invoke<string[]>("get_memory").then(setMemory).catch(() => {});
    invoke<{ folders: string[] }>("get_knowledge").then((k) => setFolders(k.folders)).catch(() => {});
    invoke<Phone>("phone_state").then(setPhone).catch(() => {});
    let quiet = 0;
    const uns = [
      listen<number>("jarvis-speaking", ({ payload }) => {
        clearTimeout(quiet);
        setSpeaking(payload > 0);
        if (payload > 0) quiet = window.setTimeout(() => setSpeaking(false), payload + 300);
      }),
      listen<Routine[]>("routines", ({ payload }) => setRoutines(payload)),
      listen<string[]>("memory", ({ payload }) => setMemory(payload)),
      listen<string[]>("knowledge", ({ payload }) => setFolders(payload)),
    ];
    return () => { clearInterval(t); clearInterval(p); clearTimeout(quiet); uns.forEach((u) => u.then((f) => f())); };
  }, []);

  const ask = live(view.state) ? view.items.find((a): a is Extract<Item, { k: "approval" }> => a.k === "approval" && !a.decision) : undefined;
  const hearing = mic.on && mic.listening;
  const running = view.state === "running";
  const mode = ask ? "asking" : speaking ? "speaking" : running ? "thinking" : view.state === "failed" ? "failed" : hearing ? "listening" : view.state === "waiting" || view.state === "done" ? "done" : "idle";
  const ready = brain.state === "ready";
  const lastAgent = view.items.reduce((n, it, i) => (it.k !== "step" && it.k !== "approval" && it.role === "agent" ? i : n), -1) - Math.max(0, view.items.length - 14);
  const lines = view.items.slice(-14).map((it, i) => {
    if (it.k === "step") return <p key={i} className="jv-line jv-step">{describe(it as Step, view.names)}</p>;
    if (it.k === "approval") return <p key={i} className="jv-line warn">{J.approvalLine(it.action)}</p>;
    return <p key={i} className={`jv-line ${it.role}`}><span className="who">{it.role === "user" ? J.you : it.role === "agent" ? J.nebula : ""}</span>{i === lastAgent ? <Typed text={it.text} /> : it.text}</p>;
  });

  /** The command bar, or a quick command: a reply when Nebula is waiting for one, otherwise a task (queued while one runs). */
  async function send(quick?: string) {
    const t = (quick ?? text).trim();
    if (!t) return;
    if (await onLocal(t)) { if (quick === undefined) setText(""); return; }
    try {
      if (view.state === "waiting") await invoke("send_message", { text: t });
      else await invoke<string>("queue_task", { text: t });
      if (quick === undefined) setText("");
    } catch (e) { err(e); }
  }
  // M mutes or unmutes, / goes to the command bar (not while typing somewhere)
  const micRef = useRef(onMic);
  micRef.current = onMic;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || (e.target as HTMLElement)?.closest?.("input, textarea, select, [role=menu]")) return;
      if (e.key.toLowerCase() === "m") { e.preventDefault(); micRef.current(); }
      else if (e.key === "/") { e.preventDefault(); inputRef.current?.focus(); }
      else if (e.key.toLowerCase() === "s") { e.preventDefault(); toggleSounds(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // a chime when Nebula's mode changes or the mic opens or closes (not on the first render)
  const seen = useRef({ mode: "", mic: mic.on });
  useEffect(() => {
    if (seen.current.mode && seen.current.mode !== mode && mode !== "idle") sfx.mode(mode);
    if (seen.current.mic !== mic.on) sfx.mic(mic.on);
    seen.current = { mode, mic: mic.on };
  }, [mode, mic.on]);
  const toggleSounds = () => setSounds((v) => { setSfx(!v); return !v; });
  /** A typed or quick "timer" command: Nebula times it itself. */
  function timer(t: string) {
    const p = parseTimer(t);
    if (!p) return false;
    addTimer(p.sec, p.label);
    sfx.mode("done");
    return true;
  }
  const customTimer = () => { if (timer(/\b(timer|countdown)\b/i.test(timerText) ? timerText : `timer ${timerText}`)) setTimerText(""); };
  // the targeting reticle follows the pointer, and the side columns lean toward it (CSS variables, no re-render)
  const raf = useRef(0);
  const aim = (e: React.PointerEvent<HTMLElement>) => {
    const el = e.currentTarget, r = el.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    cancelAnimationFrame(raf.current);
    raf.current = requestAnimationFrame(() => {
      el.style.setProperty("--mx", `${x}px`); el.style.setProperty("--my", `${y}px`);
      el.style.setProperty("--px", ((x / r.width) * 2 - 1).toFixed(3)); el.style.setProperty("--py", ((y / r.height) * 2 - 1).toFixed(3));
      const tag = el.querySelector<HTMLElement>(".jv-reticle b");
      if (tag) tag.textContent = `X ${String(Math.round(x)).padStart(4, "0")} · Y ${String(Math.round(y)).padStart(4, "0")}`;
    });
  };
  // a ring of light where you click, like touching a hologram
  const rippleId = useRef(0);
  const [ripples, setRipples] = useState<{ id: number; x: number; y: number }[]>([]);
  const ripple = (e: React.PointerEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).closest("input, textarea")) return;
    if ((e.target as HTMLElement).closest("button")) sfx.tap();
    const r = e.currentTarget.getBoundingClientRect(), id = ++rippleId.current;
    setRipples((rs) => [...rs.slice(-4), { id, x: e.clientX - r.left, y: e.clientY - r.top }]);
  };
  const setConfKey = (key: "jarvis" | "hud" | "dot" | "dotCalls", v: boolean) => {
    if (!conf) return;
    setConf({ ...conf, [key]: v });
    const done = key === "hud" ? invoke("hud_show", { on: v }) : key === "dot" ? invoke("dot_show", { on: v }) : key === "dotCalls" ? invoke("set_setting", { key, value: v })
      : invoke("set_setting", { key, value: v }).then(() => onJarvis(v));
    done.catch((e) => { setConf(conf); err(e); });
  };
  /** The voice and its key, region and choice of voice: plain settings, put back if the app refuses them. */
  const setVoiceKey = (key: "voice" | "geminiVoice" | "geminiKey" | "azureVoice" | "azureKey" | "azureRegion", v: string) => {
    if (!conf) return;
    const before = conf;
    setConf({ ...conf, ...(key === "geminiKey" ? { geminiKeySet: !!v.trim() } : key === "azureKey" ? { azureKeySet: !!v.trim() } : { [key]: v }) });
    invoke("set_setting", { key, value: v }).then(() => { if (key === "geminiKey") setGemKey(""); if (key === "azureKey") setAzKey(""); }).catch((e) => { setConf(before); err(e); });
  };
  /** Azure needs both: the key (when a new one is typed) and the region. */
  const saveAzure = () => { if (azKey.trim()) setVoiceKey("azureKey", azKey); if (azRegion.trim() !== conf?.azureRegion) setVoiceKey("azureRegion", azRegion); };
  const hear = () => { setVoice("loading"); say(S.jarvis.sample).then(() => setVoice("ready")).catch((e) => { setVoice("ready"); err(e); }); };
  const saveRoutine = () => invoke("save_routine", { name: draft.name, task: draft.task, at: draft.at }).then(() => setDraft({ name: "", task: "", at: "" })).catch(err);
  const addFact = () => { const f = fact.trim(); if (f) invoke("add_memory", { fact: f }).then(() => setFact("")).catch(err); };
  const days = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  const midnight = new Date(now).setHours(0, 0, 0, 0), y0 = new Date(now.getFullYear(), 0, 1).getTime(), y1 = new Date(now.getFullYear() + 1, 0, 1).getTime();
  const dayPct = ((now.getTime() - midnight) / 864e5) * 100, weekPct = ((((now.getDay() + 6) % 7) + (now.getTime() - midnight) / 864e5) / 7) * 100, yearPct = ((now.getTime() - y0) / (y1 - y0)) * 100;
  const up = stats.up ?? 0;

  // ---- the blocks; the layout at the end decides which column each goes in ----
  const when = (
    <Panel key="when" n={1} title={J.time} className="jv-when">
      <div className="jv-when-in">
        <DateRing now={now} />
        <div>
          <p className="jv-day">{now.toLocaleDateString([], { weekday: "long" })}</p>
          <p className="jv-clock">{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })}<sup>{String(now.getSeconds()).padStart(2, "0")}</sup></p>
          <p className="jv-date">{now.toLocaleDateString([], { day: "numeric", month: "long", year: "numeric" })}</p>
        </div>
      </div>
      <div className="jv-progress">{([[J.dayDone, dayPct], [J.weekDone, weekPct], [J.yearDone, yearPct]] as const).map(([l, v]) => (
        <p key={l}><span>{l}</span><i><b style={{ width: `${v}%` }} /></i><em>{Math.floor(v)}%</em></p>
      ))}</div>
    </Panel>
  );
  const gauges = (
    <Panel key="gauges" n={2} title={J.system}>
      <div className="jv-gauges">
        <Gauge label={J.cpu} pct={stats.cpu} />
        <Gauge label={J.ram} pct={stats.mem?.pct ?? null} />
        <Gauge label={J.disk} pct={stats.disk?.pct ?? null} />
      </div>
      <Bar label={J.memory} pct={stats.mem?.pct ?? null} value={stats.mem ? J.gb(stats.mem.used, stats.mem.total) : "—"} />
      <Bar label={J.drive} pct={stats.disk?.pct ?? null} value={stats.disk ? J.free(stats.disk.free, stats.disk.total) : "—"} />
      <p className="jv-uptime"><span>{J.uptime}</span><b>{J.dur(Math.floor(up / 3600), Math.floor((up % 3600) / 60))}</b></p>
    </Panel>
  );
  const system = (
    <Panel key="system" n={3} title={J.link}>
      <div className="jv-rows">
        <p><span>{J.status}</span><b className={ready ? "ok" : "bad"}>{ready ? J.online : J.offline}</b></p>
        <p><span>{J.procs}</span><b>{stats.procs ?? "—"}</b></p>
        <p><span>{J.voice}</span><b>{J.voiceName}</b></p>
        <p><span>{J.mic}</span><b className={hearing ? "ok" : ""}>{hearing ? J.modes.listening : J.muted}</b></p>
      </div>
      <Menu label={S.controls.agent} value={agent} items={agentItems()} up={false} disabled={live(view.state)} onPick={(v) => onAgent(v as Agent)} />
      {!ready && <p className="jv-note">{brain.text}</p>}
    </Panel>
  );
  const bat = stats.bat;
  const power = (
    <Panel key="power" n={7} title={J.power} className="jv-power">
      <div className="jv-power-in">
        <Cell bat={bat} />
        <div className="jv-power-tx">
          <b className={bat?.charging ? "ok" : bat && bat.pct <= 20 ? "bad" : ""}>{!bat ? J.noBattery : bat.charging ? J.charging : J.onBattery}</b>
          {bat && (bat.charging || bat.left) && <span>{bat.charging ? J.plugged : J.left(bat.left!)}</span>}
          {bat?.saver && <span className="warn">{J.saver}</span>}
        </div>
      </div>
      <div className="jv-net">
        <Globe />
        <div className="jv-net-tx">
          <p><span><ArrowDown size={13} aria-hidden />{J.down}</span><b>{stats.net ? J.rate(stats.net.down) : "—"}</b></p>
          <p className="up"><span><ArrowUp size={13} aria-hidden />{J.upload}</span><b>{stats.net ? J.rate(stats.net.up) : "—"}</b></p>
          <NetSpark down={hist.down} up={hist.up} />
        </div>
      </div>
    </Panel>
  );
  const ticker = [
    `${J.cpu} ${stats.cpu ?? "—"}%`, `${J.ram} ${stats.mem?.pct ?? "—"}%`, `${J.disk} ${stats.disk?.pct ?? "—"}%`,
    bat ? `${J.battery} ${bat.pct}%${bat.charging ? " ⚡" : ""}` : J.noBattery,
    `${J.net} ↓ ${stats.net ? J.rate(stats.net.down) : "—"} ↑ ${stats.net ? J.rate(stats.net.up) : "—"}`,
    `${J.procs} ${stats.procs ?? "—"}`, `${J.uptime} ${J.dur(Math.floor(up / 3600), Math.floor((up % 3600) / 60))}`,
    `${J.mic} ${hearing ? J.modes.listening : J.muted}`, J.queue(queue.length), J.modes[mode],
    ...timers.map((t) => `${t.label || S.timers.unnamed} ${clock((t.end - now.getTime()) / 1000)}`),
  ].join("   ◆   ");
  const center = (
    <div key="center" className="jv-center">
      <div className="jv-title"><Wordmark /><p>{J.tagline}</p></div>
      {timers.length > 0 && <div className="jv-timers" aria-label={S.timers.title}>{timers.map((t) => {
        const left = (t.end - now.getTime()) / 1000;
        return (
          <div key={t.id} className={`jv-timer ${left <= 10 ? "hot" : ""}`} style={{ "--p": Math.max(0, left * 1000 / t.total) } as CSSProperties}>
            {t.kind === "alarm" ? <AlarmClock size={14} aria-hidden /> : t.kind === "reminder" ? <Bell size={14} aria-hidden /> : <TimerIcon size={14} aria-hidden />}
            <span>{t.label || S.timers.unnamed}</span><b>{clock(left)}</b>
            <button type="button" className="jv-icon" aria-label={S.timers.cancel(t.label)} onClick={() => cancelTimer(t.id)}><X size={12} aria-hidden /></button>
          </div>
        );
      })}</div>}
      <Hub mode={mode} now={now} hist={hist} stats={stats} onTap={onMic} />
      <div className="jv-voice">
        <div className={`jv-eq ${mode}`} aria-hidden>{Array.from({ length: 20 }, (_, i) => <i key={i} style={{ "--i": i } as CSSProperties} />)}</div>
        <p className={`jv-mode ${mode}`} aria-live="polite"><i aria-hidden />{J.modes[mode]}</p>
        <div className={`jv-eq ${mode} flip`} aria-hidden>{Array.from({ length: 20 }, (_, i) => <i key={i} style={{ "--i": i } as CSSProperties} />)}</div>
      </div>
      {ask ? (
        <div className="jv-ask" role="alert">
          <p>{ask.action}</p>
          {ask.where && <p className="jv-note">{ask.where}</p>}
          <div className="jv-row center">
            <button type="button" className="jv-btn primary" onClick={() => invoke("answer_approval", { id: ask.id, decision: "approve" }).catch(err)}>{S.approval.approve}</button>
            <button type="button" className="jv-btn" onClick={() => invoke("answer_approval", { id: ask.id, decision: "deny" }).catch(err)}>{S.approval.deny}</button>
          </div>
        </div>
      ) : (
        <div className="jv-row center">
          <button type="button" className={`jv-mic ${mic.on ? "on" : ""}`} onClick={onMic} aria-pressed={mic.on}>
            {mic.on ? <Mic size={18} aria-hidden /> : <MicOff size={18} aria-hidden />}{mic.on ? J.mute : J.unmute}
          </button>
          {running && <button type="button" className="jv-btn danger" onClick={onStop}><Square size={12} fill="currentColor" aria-hidden />{S.run.stop}</button>}
        </div>
      )}
      <div className="jv-media" aria-label={J.media} onWheel={(e) => media(e.deltaY < 0 ? "up" : "down")} title={J.wheel}>
        <button type="button" onClick={() => media("prev")} aria-label={S.local.media.prev} title={S.local.media.prev}><SkipBack size={15} aria-hidden /></button>
        <button type="button" className="big" onClick={() => media("play")} aria-label={S.local.media.play} title={S.local.media.play}><Play size={14} aria-hidden /><Pause size={14} aria-hidden /></button>
        <button type="button" onClick={() => media("next")} aria-label={S.local.media.next} title={S.local.media.next}><SkipForward size={15} aria-hidden /></button>
        <span className="sep" aria-hidden />
        <button type="button" onClick={() => media("down")} aria-label={S.local.media.down} title={S.local.media.down}><Volume1 size={15} aria-hidden /></button>
        <button type="button" onClick={() => media("mute")} aria-label={S.local.media.mute} title={S.local.media.mute}><VolumeX size={15} aria-hidden /></button>
        <button type="button" onClick={() => media("up")} aria-label={S.local.media.up} title={S.local.media.up}><Volume2 size={15} aria-hidden /></button>
        <span className="sep" aria-hidden />
        <button type="button" onClick={() => invoke("lock_pc").catch(err)} aria-label={J.lock} title={J.lock}><Lock size={14} aria-hidden /></button>
      </div>
      <p className={`jv-hint ${mic.error ? "warn" : ""}`}>{mic.error || (mic.on ? J.micOnHint : J.micOffHint)}</p>
    </div>
  );
  const convo = (
    <Panel key="convo" n={4} title={J.log} className="jv-convo">
      <div className="jv-transcript" aria-live="polite">{lines.length ? lines : <p className="jv-line info">{J.empty}</p>}</div>
      <div className="jv-chips" aria-label={J.quick}>
        {routines.map((r) => <button key={r.name} type="button" className="jv-chip routine" onClick={() => send(r.task)} disabled={!ready} title={r.task}><Play size={11} aria-hidden />{r.name}</button>)}
        {J.suggest.map((q) => <button key={q} type="button" className="jv-chip" onClick={() => send(q)} disabled={!ready}>{q}</button>)}
      </div>
      <div className="jv-command">
        <span className="jv-prompt" aria-hidden>›</span>
        <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") send(); else if (e.key === "Escape") e.currentTarget.blur(); }}
          placeholder={view.state === "waiting" ? J.replyPlaceholder : running ? J.nextPlaceholder : J.placeholder} aria-label={J.placeholder} disabled={!ready} title={J.keys(S.jarvis.talkKeys, S.hotkey)} />
        <button type="button" className="jv-icon" aria-label={S.composer.send} disabled={!text.trim() || !ready} onClick={() => send()}><ArrowUp size={16} aria-hidden /></button>
      </div>
      <p className="jv-hint">{J.keys(S.jarvis.talkKeys, S.hotkey)}</p>
    </Panel>
  );
  const modules = (
    <Panel key="modules" n={5} title={J.modules} className="jv-modules">
      <div className="jv-tabs" role="tablist" aria-label={J.modules}>
        {(["routines", "timers", "memory", "knowledge", "phone", "voice"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{J.tabs[k]}</button>
        ))}
      </div>
      {tab === "routines" && <div className="jv-tab" role="tabpanel">
        <p className="jv-note">{T.routinesHint}</p>
        <ul className="jv-list">{routines.length === 0 ? <li className="jv-note">{T.routinesEmpty}</li> : routines.map((r) => (
          <li key={r.name}><span><b>{r.name}</b>{r.at && <em> · {r.at}</em>}<small>{r.task}</small></span>
            <button type="button" className="jv-icon" aria-label={T.routineRun(r.name)} onClick={() => invoke("queue_task", { text: r.task }).catch(err)}><Play size={13} aria-hidden /></button>
            <button type="button" className="jv-icon" aria-label={T.routineDelete(r.name)} onClick={() => invoke("delete_routine", { name: r.name }).catch(err)}><X size={13} aria-hidden /></button></li>
        ))}</ul>
        <div className="jv-form">
          <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder={T.routineName} aria-label={T.routineName} maxLength={60} />
          <input value={draft.at} onChange={(e) => setDraft({ ...draft, at: e.target.value })} type="time" aria-label={T.routineAt} title={T.routineAt} />
          <input className="wide" value={draft.task} onChange={(e) => setDraft({ ...draft, task: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") saveRoutine(); }} placeholder={T.routineTask} aria-label={T.routineTask} />
          <button type="button" className="jv-btn" onClick={saveRoutine} disabled={!draft.name.trim() || !draft.task.trim()}>{T.routineSave}</button>
        </div>
      </div>}
      {tab === "timers" && <div className="jv-tab" role="tabpanel">
        <div className="jv-sw">
          <b className={sw.at ? "run" : ""}>{fmtSw(swNow())}</b>
          <button type="button" className="jv-icon" aria-label={sw.at ? J.swPause : J.swStart} title={sw.at ? J.swPause : J.swStart}
            onClick={() => setSw(sw.at ? { ...sw, at: null, banked: swNow() } : { ...sw, at: performance.now() })}>{sw.at ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}</button>
          <button type="button" className="jv-icon" aria-label={J.swLap} title={J.swLap} disabled={!sw.at} onClick={() => setSw({ ...sw, laps: [swNow(), ...sw.laps].slice(0, 20) })}><Flag size={14} aria-hidden /></button>
          <button type="button" className="jv-icon" aria-label={J.swReset} title={J.swReset} disabled={!sw.at && !sw.banked} onClick={() => setSw({ at: null, banked: 0, laps: [] })}><RotateCcw size={14} aria-hidden /></button>
        </div>
        {sw.laps.length > 0 && <ol className="jv-laps">{sw.laps.map((l, i) => <li key={i}><span>{J.lap(sw.laps.length - i)}</span><b>{fmtSw(l)}</b></li>)}</ol>}
        <div className="jv-presets">{[1, 3, 5, 10, 15, 25, 45, 60].map((m) => <button key={m} type="button" className="jv-chip" onClick={() => { addTimer(m * 60); sfx.mode("done"); }}>{m < 60 ? `${m}m` : "1h"}</button>)}</div>
        <div className="jv-form one">
          <input value={timerText} onChange={(e) => setTimerText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") customTimer(); }} placeholder={S.timers.custom} aria-label={S.timers.custom} maxLength={60} />
          <button type="button" className="jv-btn" onClick={customTimer} disabled={!timerText.trim()}>{S.timers.start}</button>
        </div>
        <ul className="jv-list">{timers.length === 0 ? <li className="jv-note">{S.timers.empty}</li> : timers.map((t) => (
          <li key={t.id} className="jv-timer-row" style={{ "--p": Math.max(0, (t.end - now.getTime()) / t.total) } as CSSProperties}>
            <span><b>{t.label || S.timers.unnamed}</b><small>{S.timers.span(Math.round(t.total / 1000))}</small></span>
            <b className="jv-timer-left">{clock((t.end - now.getTime()) / 1000)}</b>
            <button type="button" className="jv-icon" aria-label={S.timers.cancel(t.label)} onClick={() => cancelTimer(t.id)}><X size={13} aria-hidden /></button>
          </li>
        ))}</ul>
      </div>}
      {tab === "memory" && <div className="jv-tab" role="tabpanel">
        <p className="jv-note">{T.memoryHint}</p>
        <ul className="jv-list">{memory.length === 0 ? <li className="jv-note">{T.memoryEmpty}</li> : memory.map((f, i) => (
          <li key={i}><span>{f}</span><button type="button" className="jv-icon" aria-label={T.memoryDelete(f)} onClick={() => invoke("delete_memory", { index: i }).catch(err)}><X size={13} aria-hidden /></button></li>
        ))}</ul>
        <div className="jv-form one">
          <input value={fact} onChange={(e) => setFact(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") addFact(); }} placeholder={T.memoryAdd} aria-label={T.memoryAdd} maxLength={300} />
          <button type="button" className="jv-btn" onClick={addFact} disabled={!fact.trim()}>{T.memoryAddButton}</button>
        </div>
      </div>}
      {tab === "knowledge" && <div className="jv-tab" role="tabpanel">
        <p className="jv-note">{T.knowledgeHint}</p>
        <ul className="jv-list">{folders.length === 0 ? <li className="jv-note">{T.knowledgeEmpty}</li> : folders.map((f) => (
          <li key={f}><span className="mono">{f}</span><button type="button" className="jv-icon" aria-label={T.knowledgeRemove(f)} onClick={() => invoke("remove_knowledge", { folder: f }).catch(err)}><X size={13} aria-hidden /></button></li>
        ))}</ul>
        <button type="button" className="jv-btn" onClick={() => invoke<string | null>("pick_folder").then((f) => f && invoke("add_knowledge", { folder: f })).catch(err)}><FolderPlus size={14} aria-hidden />{T.knowledgeAdd}</button>
      </div>}
      {tab === "phone" && <div className="jv-tab" role="tabpanel">
        <label className="jv-toggle"><span>{T.phone}</span><Switch label={T.phone} on={phone.on} onChange={(v) => invoke<Phone>("set_phone", { on: v }).then(setPhone).catch(err)} /></label>
        <p className="jv-note">{T.phoneHint}</p>
        {phone.on && <div className="jv-phone"><span>{T.phoneOpen}</span><b>{phone.url ?? "—"}</b><span>{T.phoneCode}</span><b>{phone.code}</b></div>}
        {phone.on && <p className="jv-note">{T.phoneNote}</p>}
      </div>}
      {tab === "voice" && <div className="jv-tab" role="tabpanel">
        {conf && <>
          <label className="jv-toggle"><span>{T.jarvis}</span><Switch label={T.jarvis} on={conf.jarvis} onChange={(v) => setConfKey("jarvis", v)} /></label>
          <p className="jv-note">{T.jarvisHint}</p>
          <label className="jv-toggle"><span>{T.voicePick}</span><Menu label={T.voicePick} value={conf.voice} up={false} items={Object.keys(T.voices).map((value) => ({ value, label: T.voices[value], hint: T.voiceHints[value] }))} onPick={(v) => setVoiceKey("voice", v)} /></label>
          {conf.voice === "gemini" ? <>
            <label className="jv-toggle"><span>{T.geminiVoice}</span><Menu label={T.geminiVoice} value={conf.geminiVoice} up={false} items={["Charon", "Fenrir", "Puck", "Kore", "Aoede"].map((value) => ({ value, label: value, hint: T.geminiVoiceHints[value] }))} onPick={(v) => setVoiceKey("geminiVoice", v)} /></label>
            <div className="jv-form one"><input type="password" value={gemKey} onChange={(e) => setGemKey(e.target.value)} placeholder={conf.geminiKeySet ? T.geminiKeySaved : T.geminiKey} aria-label={T.geminiKey} autoComplete="off" spellCheck={false}
              onKeyDown={(e) => { if (e.key === "Enter" && gemKey.trim()) setVoiceKey("geminiKey", gemKey); }} />
              <button type="button" className="jv-btn" disabled={!gemKey.trim()} onClick={() => setVoiceKey("geminiKey", gemKey)}>{T.localModelSave}</button></div>
            <p className="jv-note">{T.geminiHint}</p>
          </> : conf.voice === "azure" ? <>
            <label className="jv-toggle"><span>{T.azureVoice}</span><Menu label={T.azureVoice} value={conf.azureVoice} up={false} items={Object.keys(T.azureVoices).map((value) => ({ value, label: T.azureVoices[value], hint: T.azureVoiceHints[value] }))} onPick={(v) => setVoiceKey("azureVoice", v)} /></label>
            <div className="jv-form one"><input type="password" value={azKey} onChange={(e) => setAzKey(e.target.value)} placeholder={conf.azureKeySet ? T.geminiKeySaved : T.azureKey} aria-label={T.azureKey} autoComplete="off" spellCheck={false}
              onKeyDown={(e) => { if (e.key === "Enter") saveAzure(); }} /></div>
            <div className="jv-form one"><input value={azRegion} onChange={(e) => setAzRegion(e.target.value)} placeholder={T.azureRegion} aria-label={T.azureRegion} autoComplete="off" spellCheck={false}
              onKeyDown={(e) => { if (e.key === "Enter") saveAzure(); }} />
              <button type="button" className="jv-btn" disabled={!azKey.trim() && azRegion.trim() === conf.azureRegion} onClick={saveAzure}>{T.localModelSave}</button></div>
            <p className="jv-note">{T.azureHint}</p>
          </> : null}
          <label className="jv-toggle"><span>{T.hud}</span><Switch label={T.hud} on={conf.hud} onChange={(v) => setConfKey("hud", v)} /></label>
          <p className="jv-note">{T.hudHint}</p>
          <label className="jv-toggle"><span>{T.dot}</span><Switch label={T.dot} on={conf.dot} onChange={(v) => setConfKey("dot", v)} /></label>
          <p className="jv-note">{T.dotHint}</p>
          <label className="jv-toggle"><span>{T.dotCalls}</span><Switch label={T.dotCalls} on={conf.dotCalls} disabled={!conf.dot} onChange={(v) => setConfKey("dotCalls", v)} /></label>
          <p className="jv-note">{T.dotCallsHint}</p>
        </>}
        {conf?.voice === "alan" && <p className="jv-note">{voice === "missing" ? T.voiceDownload : T.voiceHint}</p>}
        <p className="jv-note">{T.wakeHint}</p>
      </div>}
    </Panel>
  );
  const upNext = (
    <Panel key="queue" n={6} title={J.queue(queue.length)} className="jv-upnext" aside={queue.length > 0 && !live(view.state) ? <button type="button" className="jv-btn sm" onClick={() => invoke("run_next").catch(err)}>{S.queue.runNext}</button> : undefined}>
      <ol className="jv-queue">{queue.length === 0 ? <li className="jv-note">{J.queueEmpty}</li> : queue.map((t, i) => (
        <li key={i}><span>{t}</span><button type="button" className="jv-icon" aria-label={S.queue.remove(t)} onClick={() => invoke("remove_queued", { index: i }).catch(err)}><X size={13} aria-hidden /></button></li>
      ))}</ol>
    </Panel>
  );
  const cols: ReactNode[][] = size.layout === "wide" ? [[when, gauges, upNext], [system, power, modules], [center], [convo]]
    : size.layout === "std" ? [[when, gauges, convo], [center], [system, power, modules, upNext]]
    : [[center], [convo, when, gauges], [system, power, modules, upNext]];

  return (
    <main ref={root} className={`jv ${size.layout} ${size.z < 1 ? "tight" : ""}`} data-mode={mode} data-hue={hue} style={{ "--hue": `${HUES.find(([n]) => n === hue)![1]}deg` } as CSSProperties} aria-label={J.title} onPointerDown={ripple} onPointerMove={aim}>
      <div className="jv-bg" aria-hidden>
      <div className="jv-aurora"><i /><i /><i /></div>
      <div className="jv-stream l">{STREAM}</div><div className="jv-stream r">{STREAM}</div>
      <svg className="jv-halo" viewBox="-500 -500 1000 1000" aria-hidden>
        <circle r="480" className="a" /><circle r="440" className="b" /><circle r="400" className="c" /><circle r="330" className="d" />
        <g className="t">{Array.from({ length: 120 }, (_, i) => <line key={i} x1="0" y1={i % 10 ? -452 : -462} x2="0" y2="-444" transform={`rotate(${i * 3})`} />)}</g>
      </svg>
      </div>
      <Dust />
      <div className="jv-alert" aria-hidden />
      <div className="jv-hudframe" aria-hidden>
        <i className="tl" /><i className="tr" /><i className="bl" /><i className="br" />
        <span className="l">{J.os} · {J.session} <Session /></span><span className="r">{J.linkTo(agent)} · <Fps /> {J.fps}</span>
      </div>
      <div className="jv-reticle" aria-hidden><i className="h" /><i className="v" /><span className="ring" /><b /></div>

      {ripples.map((r) => <span key={r.id} className="jv-ripple" style={{ left: r.x, top: r.y }} aria-hidden onAnimationEnd={() => setRipples((rs) => rs.filter((x) => x.id !== r.id))} />)}
      <div className="jv-boot" aria-hidden>
        <div className="jv-boot-ring"><svg viewBox="-60 -60 120 120"><circle r="52" className="t" /><circle r="52" className="v" /><circle r="44" className="d" /></svg><b /></div>
        {J.boot.map((l, i) => <p key={l} style={{ "--i": i } as CSSProperties}>{i === J.boot.length - 1 ? `[ ${l} ]` : `› ${l} ... ok`}</p>)}
      </div>
      <div className="jv-grain" aria-hidden />
      <div className="jv-stage" style={{ zoom: size.z }}>
        <ol className="jv-days" aria-hidden>
          <li className="lbl">{now.toLocaleDateString([], { month: "short" })} · {J.week(isoWeek(now))}</li>
          {Array.from({ length: days }, (_, i) => <li key={i} className={i + 1 === now.getDate() ? "on" : i + 1 < now.getDate() ? "past" : ""}>{String(i + 1).padStart(2, "0")}</li>)}
        </ol>
        <div className="jv-ticker" aria-label={J.ticker}><div><span>{ticker}</span><span aria-hidden>{ticker}</span></div></div>
        <div className="jv-grid">{cols.map((c, i) => <div key={i} className="jv-col">{c}</div>)}</div>
        <nav className="jv-dock" aria-label={J.dock}>
          <DockButton icon={mic.on ? Mic : MicOff} label={mic.on ? J.mute : J.unmute} on={mic.on} onClick={onMic} kind="mic" />
          <DockButton icon={Square} label={S.run.stop} onClick={onStop} disabled={!running} kind="stop" />
          <DockButton icon={ListEnd} label={S.queue.runNext} onClick={() => invoke("run_next").catch(err)} disabled={!queue.length || live(view.state)} />
          <DockButton icon={voice === "loading" ? LoaderCircle : Volume2} label={T.hearIt} onClick={hear} disabled={voice === "loading" || !conf?.jarvis} />
          <DockButton icon={AppWindow} label={T.hud} on={!!conf?.hud} onClick={() => setConfKey("hud", !conf?.hud)} disabled={!conf} />
          <DockButton icon={full ? Minimize : Maximize} label={full ? J.exitFull : J.full} on={full} onClick={onFull} />
          <DockButton icon={Activity} label={J.report} onClick={() => onLocal("status report")} />
          <DockButton icon={sounds ? Volume2 : VolumeX} label={sounds ? J.sounds : J.soundsOff} on={sounds} onClick={toggleSounds} />
          <DockButton icon={House} label={J.tasks} onClick={() => onNav("home")} />
          <DockButton icon={Gear} label={T.title} onClick={() => onNav("settings")} />
          <div className="jv-hues" role="radiogroup" aria-label={J.colour}>
            {HUES.map(([n, d]) => <button key={n} type="button" role="radio" aria-checked={hue === n} aria-label={J.hues[n]} title={J.hues[n]} className={hue === n ? "on" : ""} style={{ "--h": `${d}deg` } as CSSProperties} onClick={() => pickHue(n)} />)}
            <small>{J.colour}</small>
          </div>
        </nav>
      </div>
    </main>
  );
}

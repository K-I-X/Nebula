// Jarvis screen's core: a slowly turning neural sphere (points on a globe, each linked to its
// nearest neighbours, light pulses running along the links). Its colour and speed follow the mode.
import { useEffect, useRef } from "react";

type P = [number, number, number];

const COLOR: Record<string, string> = { idle: "56,212,255", thinking: "120,230,255", listening: "92,242,166", asking: "255,181,71", done: "56,212,255", failed: "255,107,120" };
const SPEED: Record<string, number> = { idle: 0.18, thinking: 0.9, listening: 0.45, asking: 0.25, done: 0.15, failed: 0.08 };

/** n points spread evenly over a sphere (golden-angle spiral), radius 0.82..1 so it looks organic. */
export function points(n: number): P[] {
  const out: P[] = [];
  for (let i = 0; i < n; i++) {
    const y = 1 - (2 * (i + 0.5)) / n, r = Math.sqrt(1 - y * y), a = i * 2.399963229728653;
    const k = 0.82 + 0.18 * Math.abs(Math.sin(i * 12.9898) * 43758.5453 % 1);
    out.push([Math.cos(a) * r * k, y * k, Math.sin(a) * r * k]);
  }
  return out;
}

/** Each point linked to its `k` nearest neighbours, each link once. */
export function links(ps: P[], k: number): [number, number][] {
  const seen = new Set<string>(), out: [number, number][] = [];
  ps.forEach((p, i) => {
    ps.map((q, j) => [j, (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2] as const)
      .filter(([j]) => j !== i).sort((a, b) => a[1] - b[1]).slice(0, k)
      .forEach(([j]) => { const key = i < j ? `${i}-${j}` : `${j}-${i}`; if (!seen.has(key)) { seen.add(key); out.push(i < j ? [i, j] : [j, i]); } });
  });
  return out;
}

const PTS = points(110);
const LINKS = links(PTS, 3);

export function Sphere({ mode }: { mode: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;

  useEffect(() => {
    const c = ref.current!, maybe = c.getContext("2d");
    if (!maybe) return;
    const ctx = maybe;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0, angle = 0.6, last = performance.now(), w = 0, h = 0;
    const pulses = Array.from({ length: 14 }, (_, i) => ({ link: (i * 37) % LINKS.length, t: (i * 0.13) % 1 }));
    const size = () => {
      const r = c.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2);
      w = r.width; h = r.height; c.width = Math.round(w * dpr); c.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const ro = new ResizeObserver(() => { size(); if (still) draw(0); });
    ro.observe(c); size();

    function draw(dt: number) {
      const m = modeRef.current, rgb = COLOR[m] ?? COLOR.idle, t = performance.now() / 1000;
      angle += dt * (SPEED[m] ?? 0.2);
      const R = Math.min(w, h) * 0.42 * (1 + (m === "listening" ? 0.04 : 0.015) * Math.sin(t * (m === "listening" ? 5 : 1.6)));
      const cx = w / 2, cy = h / 2, ca = Math.cos(angle), sa = Math.sin(angle), tilt = 0.35, ct = Math.cos(tilt), st = Math.sin(tilt);
      // rotate about y, tilt about x, simple perspective
      const proj = PTS.map(([x, y, z]) => {
        const x1 = x * ca + z * sa, z1 = -x * sa + z * ca, y1 = y * ct - z1 * st, z2 = y * st + z1 * ct;
        const s = 2.6 / (2.6 + z2);
        return [cx + x1 * R * s, cy + y1 * R * s, z2] as const;
      });
      ctx.clearRect(0, 0, w, h);
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * 0.75);
      glow.addColorStop(0, `rgba(255,255,255,0.9)`); glow.addColorStop(0.12, `rgba(${rgb},0.55)`); glow.addColorStop(1, `rgba(${rgb},0)`);
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(cx, cy, R * 0.75, 0, Math.PI * 2); ctx.fill();
      ctx.lineWidth = 1;
      for (const [a, b] of LINKS) {
        const p = proj[a], q = proj[b], d = (p[2] + q[2]) / 2; // -1 front .. 1 back
        ctx.strokeStyle = `rgba(${rgb},${0.12 + 0.5 * (1 - (d + 1) / 2)})`;
        ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.lineTo(q[0], q[1]); ctx.stroke();
      }
      for (const p of proj) {
        const f = 1 - (p[2] + 1) / 2;
        ctx.fillStyle = `rgba(${f > 0.6 ? "255,255,255" : rgb},${0.35 + 0.65 * f})`;
        ctx.beginPath(); ctx.arc(p[0], p[1], 0.8 + 1.6 * f, 0, Math.PI * 2); ctx.fill();
      }
      for (const pu of pulses) {
        pu.t += dt * (0.5 + (SPEED[m] ?? 0.2));
        if (pu.t >= 1) { pu.t = 0; pu.link = Math.floor(Math.random() * LINKS.length); }
        const [a, b] = LINKS[pu.link], p = proj[a], q = proj[b];
        const x = p[0] + (q[0] - p[0]) * pu.t, y = p[1] + (q[1] - p[1]) * pu.t;
        ctx.fillStyle = "rgba(255,255,255,0.95)"; ctx.shadowColor = `rgb(${rgb})`; ctx.shadowBlur = 8;
        ctx.beginPath(); ctx.arc(x, y, 1.8, 0, Math.PI * 2); ctx.fill(); ctx.shadowBlur = 0;
      }
    }
    const loop = (now: number) => { draw(Math.min((now - last) / 1000, 0.05)); last = now; raf = requestAnimationFrame(loop); };
    if (still) draw(0); else raf = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, []);

  return <canvas ref={ref} className="jv-sphere" aria-hidden />;
}

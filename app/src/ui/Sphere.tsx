// Jarvis screen's core: a slowly turning neural sphere (points on a globe, each linked to its
// nearest neighbours, light pulses running along the links). Its colour and speed follow the mode.
import { useEffect, useRef } from "react";

type P = [number, number, number];

const COLOR: Record<string, string> = { speaking: "190,232,255", idle: "64,170,255", thinking: "110,200,255", listening: "70,235,215", asking: "255,181,71", done: "64,170,255", failed: "255,107,120" };
const SPEED: Record<string, number> = { speaking: 0.6, idle: 0.18, thinking: 0.9, listening: 0.45, asking: 0.25, done: 0.15, failed: 0.08 };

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

const PTS = points(150);
/** Three tilted rings of particles orbiting the sphere (radius in sphere radii). */
const ORBITS = [{ tilt: 1.15, yaw: 0.2, speed: 0.7, r: 1.28 }, { tilt: -0.9, yaw: 1.3, speed: -0.5, r: 1.36 }, { tilt: 0.25, yaw: 2.4, speed: 0.38, r: 1.18 }];
const LINKS = links(PTS, 3);

/** Drag it to spin it (it keeps turning, then slows back to its own pace); a tap without dragging calls onTap. */
export function Sphere({ mode, onTap }: { mode: string; onTap?: () => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const tapRef = useRef(onTap);
  tapRef.current = onTap;

  useEffect(() => {
    const c = ref.current!, maybe = c.getContext("2d");
    if (!maybe) return;
    const ctx = maybe;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0, angle = 0.6, last = performance.now(), w = 0, h = 0;
    let spinV = 0, tiltX = 0.35, flash = 0; // drag: extra turn speed (rad/s), tilt, a flash after a tap
    let down: { x: number; y: number; t: number; moved: number } | null = null;
    const onDown = (e: PointerEvent) => { down = { x: e.clientX, y: e.clientY, t: performance.now(), moved: 0 }; c.setPointerCapture(e.pointerId); };
    const onMove = (e: PointerEvent) => {
      if (!down) return;
      const dx = e.clientX - down.x, dy = e.clientY - down.y, dt = Math.max(performance.now() - down.t, 1) / 1000;
      angle += dx * 0.012; tiltX = Math.max(-0.6, Math.min(1.2, tiltX + dy * 0.008));
      spinV = (dx * 0.012) / dt * 0.5;
      down = { x: e.clientX, y: e.clientY, t: performance.now(), moved: down.moved + Math.abs(dx) + Math.abs(dy) };
      if (still) draw(0);
    };
    const onUp = () => { if (down && down.moved < 6) { flash = 1; tapRef.current?.(); } down = null; };
    c.addEventListener("pointerdown", onDown); c.addEventListener("pointermove", onMove); c.addEventListener("pointerup", onUp); c.addEventListener("pointercancel", onUp);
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
      angle += dt * ((SPEED[m] ?? 0.2) + spinV);
      spinV *= Math.pow(0.15, dt); // the push fades in a second or two
      if (!down) tiltX += (0.35 - tiltX) * Math.min(1, dt * 1.5);
      flash = Math.max(0, flash - dt * 1.6);
      const beat = m === "speaking" ? 0.06 * Math.abs(Math.sin(t * 9)) * (0.6 + 0.4 * Math.sin(t * 2.3)) : (m === "listening" ? 0.04 : 0.015) * Math.sin(t * (m === "listening" ? 5 : 1.6));
      const R = Math.min(w, h) * 0.34 * (1 + beat), spin = (SPEED[m] ?? 0.2) / 0.2;
      const cx = w / 2, cy = h / 2, ca = Math.cos(angle), sa = Math.sin(angle), tilt = tiltX, ct = Math.cos(tilt), st = Math.sin(tilt);
      // rotate about y, tilt about x, simple perspective
      const proj = PTS.map(([x, y, z]) => {
        const x1 = x * ca + z * sa, z1 = -x * sa + z * ca, y1 = y * ct - z1 * st, z2 = y * st + z1 * ct;
        const s = 2.6 / (2.6 + z2);
        return [cx + x1 * R * s, cy + y1 * R * s, z2] as const;
      });
      ctx.clearRect(0, 0, w, h);
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * (0.75 + flash * 0.6));
      glow.addColorStop(0, `rgba(255,255,255,0.9)`); glow.addColorStop(0.12, `rgba(${rgb},0.55)`); glow.addColorStop(1, `rgba(${rgb},0)`);
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(cx, cy, R * (0.75 + flash * 0.6), 0, Math.PI * 2); ctx.fill();
      ctx.globalCompositeOperation = "lighter"; // overlapping light adds up, like a hologram
      // orbiting particles with short trails, dimmer when behind the sphere
      for (const o of ORBITS) {
        const ct2 = Math.cos(o.tilt), st2 = Math.sin(o.tilt), cyw = Math.cos(o.yaw), syw = Math.sin(o.yaw);
        for (let k = 0; k < 22; k++) for (let tr = 0; tr < 4; tr++) {
          const a = (k / 22) * Math.PI * 2 + t * o.speed * Math.min(spin, 4) * 0.6 - tr * 0.04 * Math.sign(o.speed);
          const x = Math.cos(a) * o.r, z = Math.sin(a) * o.r, y1 = -z * st2, z1 = z * ct2;
          const x2 = x * cyw + z1 * syw, z2 = -x * syw + z1 * cyw, sc = 2.6 / (2.6 + z2 * 0.6);
          ctx.fillStyle = `rgba(${tr ? rgb : "255,255,255"},${(tr ? 0.45 / tr : 0.9) * (z2 > 0 ? 0.3 : 1)})`;
          ctx.beginPath(); ctx.arc(cx + x2 * R * sc, cy + y1 * R * sc, tr ? 1.1 : 1.7, 0, Math.PI * 2); ctx.fill();
        }
      }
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
      ctx.globalCompositeOperation = "source-over";
    }
    const loop = (now: number) => { draw(Math.min((now - last) / 1000, 0.05)); last = now; raf = requestAnimationFrame(loop); };
    if (still) draw(0); else raf = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); c.removeEventListener("pointerdown", onDown); c.removeEventListener("pointermove", onMove); c.removeEventListener("pointerup", onUp); c.removeEventListener("pointercancel", onUp); };
  }, []);

  return <canvas ref={ref} className="jv-sphere" aria-hidden />;
}

/** The Jarvis background: slow drifting sparks and a few falling data streams. */
export function Dust() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const c = ref.current!, maybe = c.getContext("2d");
    if (!maybe) return;
    const ctx = maybe;
    let w = 0, h = 0, raf = 0, last = performance.now();
    const rnd = (a: number, b: number) => a + Math.random() * (b - a);
    const sparks = Array.from({ length: 130 }, () => ({ x: Math.random(), y: Math.random(), v: rnd(0.004, 0.02), r: rnd(0.4, 1.6), ph: rnd(0, 6.28) }));
    const streams = Array.from({ length: 7 }, () => ({ x: Math.random(), y: rnd(-1, 1), v: rnd(0.08, 0.2), len: rnd(0.08, 0.2) }));
    const size = () => {
      const r = c.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2);
      w = r.width; h = r.height; c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const ro = new ResizeObserver(size); ro.observe(c); size();
    const loop = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.05), t = now / 1000; last = now;
      ctx.clearRect(0, 0, w, h);
      for (const p of sparks) {
        p.y -= p.v * dt; if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
        ctx.fillStyle = `rgba(150,230,255,${0.15 + 0.35 * (0.5 + 0.5 * Math.sin(t * 1.5 + p.ph))})`;
        ctx.beginPath(); ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2); ctx.fill();
      }
      for (const s of streams) {
        s.y += s.v * dt; if (s.y - s.len > 1) { s.y = rnd(-0.6, 0); s.x = Math.random(); }
        const g = ctx.createLinearGradient(0, (s.y - s.len) * h, 0, s.y * h);
        g.addColorStop(0, "rgba(64,170,255,0)"); g.addColorStop(1, "rgba(64,170,255,0.35)");
        ctx.fillStyle = g; ctx.fillRect(Math.round(s.x * w), (s.y - s.len) * h, 1, s.len * h);
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, []);
  return <canvas ref={ref} className="jv-dust" aria-hidden />;
}

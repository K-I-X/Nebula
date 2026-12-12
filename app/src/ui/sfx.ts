// The Jarvis screen's sounds: soft synthesized blips (no audio files), on unless switched off in its dock.
let ctx: AudioContext | null = null;
let on = (() => { try { return localStorage.getItem("nebula.sfx") !== "off"; } catch { return true; } })();

export const sfxOn = () => on;
export function setSfx(v: boolean) { on = v; try { localStorage.setItem("nebula.sfx", v ? "on" : "off"); } catch { /* private mode */ } }

function tone(freq: number, at: number, len: number, vol = 0.05, type: OscillatorType = "sine", to?: number) {
  // browsers only allow sound after the first click or key press
  if (!on || (!ctx && !navigator.userActivation?.hasBeenActive)) return;
  try {
    ctx ??= new AudioContext();
    const t = ctx.currentTime + at, o = ctx.createOscillator(), g = ctx.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, t);
    if (to) o.frequency.exponentialRampToValueAtTime(to, t + len);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(vol, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    o.connect(g).connect(ctx.destination);
    o.start(t);
    o.stop(t + len + 0.02);
  } catch { /* no audio device */ }
}

export const sfx = {
  /** A button press. */
  tap: () => tone(1800, 0, 0.05, 0.025, "triangle", 1200),
  /** Nebula changed what it's doing: up for listening/done, down for failed. */
  mode: (m: string) => m === "failed" ? (tone(440, 0, 0.18, 0.04, "sawtooth", 220), tone(330, 0.16, 0.25, 0.04, "sawtooth", 160))
    : m === "asking" ? (tone(880, 0, 0.12, 0.05), tone(880, 0.18, 0.12, 0.05))
    : (tone(660, 0, 0.1, 0.03), tone(990, 0.08, 0.14, 0.03)),
  /** The mic opened or closed. */
  mic: (open: boolean) => open ? tone(520, 0, 0.16, 0.04, "sine", 1040) : tone(900, 0, 0.16, 0.04, "sine", 450),
  /** A timer ended. */
  alarm: () => { for (let i = 0; i < 3; i++) { tone(1320, i * 0.32, 0.12, 0.07, "square"); tone(1760, i * 0.32 + 0.14, 0.12, 0.06, "square"); } },
};

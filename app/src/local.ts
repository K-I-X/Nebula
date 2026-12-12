// Commands Nebula handles itself, at once, without the agent: timers, reminders and alarms, media and
// volume keys, a spoken status report, locking the PC. Typed on the Jarvis screen or heard by the mic.
import { invoke } from "@tauri-apps/api/core";
import { addTimer, getTimers, parseTimer, seconds, type Kind } from "./timers";
import { say } from "./jarvis";
import { S } from "./strings";

export type MediaKey = "play" | "next" | "prev" | "up" | "down" | "mute";
export type Local = { k: "timer"; sec: number; label: string; kind: Kind } | { k: "media"; key: MediaKey } | { k: "report" } | { k: "lock" };
type Stats = { cpu: number | null; mem: { pct: number } | null; bat?: { pct: number; charging: boolean } | null };

/** "5:30 pm", "17:30", "7 am", "noon" → seconds from `now` until it next comes round, or 0. */
export function until(text: string, now = new Date()): number {
  const t = text.toLowerCase().replace(/\./g, "");
  const m = /\b(noon|midday|midnight)\b/.exec(t) ?? /\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b/.exec(t);
  if (!m) return 0;
  let h: number, min = 0;
  if (m[1] === "noon" || m[1] === "midday") h = 12;
  else if (m[1] === "midnight") h = 0;
  else {
    h = +m[1]; min = m[2] ? +m[2] : 0;
    if (!m[2] && !m[3]) return 0; // a bare number isn't a time
    if (h > 23 || min > 59 || (m[3] && (h < 1 || h > 12))) return 0;
    if (m[3] === "pm" && h < 12) h += 12;
    if (m[3] === "am" && h === 12) h = 0;
  }
  const at = new Date(now); at.setHours(h, min, 0, 0);
  if (at <= now) at.setDate(at.getDate() + 1);
  return Math.round((at.getTime() - now.getTime()) / 1000);
}

/** What `text` asks Nebula to do itself, or null if it's a task for the agent. */
export function parseLocal(text: string, now = new Date()): Local | null {
  const t = text.toLowerCase().replace(/[.!?,]+/g, "").replace(/^(please|nebula|hey nebula|ok nebula|okay nebula|jarvis) /, "").replace(/ please$/, "").trim();
  const timer = parseTimer(t);
  if (timer) return { k: "timer", ...timer, kind: "timer" };
  // reminders: "remind me in 10 minutes to call mum", "remind me to call mum at 5 pm"
  const r = /^remind me (?:(in|after|at) (.+?) (?:to|that|about) (.+)|(?:to|that|about) (.+?) (in|after|at) (.+))$/.exec(t);
  if (r) {
    const [how, when, what] = r[1] ? [r[1], r[2], r[3]] : [r[5], r[6], r[4]];
    const sec = how === "at" ? until(when, now) : seconds(when);
    if (sec > 0 && sec <= 86400) return { k: "timer", sec: Math.round(sec), label: what.trim(), kind: "reminder" };
  }
  // alarms: "set an alarm for 7 am", "wake me up at 6:45"
  const a = /^(?:set (?:an? )?alarm (?:for|at)|wake me(?: up)? at|alarm (?:for|at)?) ?(.+)$/.exec(t);
  if (a) { const sec = until(a[1], now); if (sec > 0) return { k: "timer", sec, label: a[1].trim(), kind: "alarm" }; }
  if (/^(play|pause|resume|stop)( the)? (music|song|track|video|media|playback)$|^(play|pause|resume)$/.test(t)) return { k: "media", key: "play" };
  if (/^(next|skip)( the| this)? (song|track)$|^skip( this)?$|^next$/.test(t)) return { k: "media", key: "next" };
  if (/^(previous|last|go back a|back a)( the)? (song|track)$|^previous$/.test(t)) return { k: "media", key: "prev" };
  if (/^(volume up|louder|turn (it|the volume|the sound) up|raise the volume)$/.test(t)) return { k: "media", key: "up" };
  if (/^(volume down|quieter|turn (it|the volume|the sound) down|lower the volume)$/.test(t)) return { k: "media", key: "down" };
  if (/^(mute|unmute) (the )?(volume|sound|audio|speakers)$/.test(t)) return { k: "media", key: "mute" };
  if (/^((give me )?(a |the )?(status|system) (report|status)|status|report|system check|run (a )?(system )?diagnostics?|how('s| is) (my |the )?(battery|system|computer|pc)( doing)?)$/.test(t)) return { k: "report" };
  if (/^lock (the |my )?(computer|pc|screen|workstation|laptop)$/.test(t)) return { k: "lock" };
  return null;
}

/** Do it if it's a local command: returns a line to show (empty for none), or null if it's a task for the agent. */
export async function runLocal(text: string, { voice, queue }: { voice: boolean; queue: number }): Promise<string | null> {
  const c = parseLocal(text);
  if (!c) return null;
  const speak = (s: string) => { if (voice) say(s).catch(() => {}); };
  if (c.k === "timer") {
    addTimer(c.sec, c.label, c.kind);
    speak(S.local.setSay(c.kind, c.sec, c.label));
    return S.local.set(c.kind, c.sec, c.label);
  }
  if (c.k === "media") { await invoke("media_key", { key: c.key }); return S.local.media[c.key]; }
  if (c.k === "lock") { await invoke("lock_pc"); return ""; }
  const st = await invoke<Stats>("system_stats");
  const next = getTimers().slice().sort((x, y) => x.end - y.end)[0];
  const line = S.local.report({
    time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }), cpu: st.cpu, mem: st.mem?.pct ?? null, bat: st.bat ?? null,
    timers: getTimers().length, next: next ? Math.max(1, Math.round((next.end - Date.now()) / 60000)) : 0, queue,
  });
  speak(line);
  return line;
}

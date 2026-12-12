// Timers for the Jarvis screen: "set a timer for 5 minutes" (typed or said) or the Timers buttons.
// They live in the window, so they run on whichever screen is open; when one ends, App rings and speaks.
import { useSyncExternalStore } from "react";

export type Kind = "timer" | "reminder" | "alarm";
export type Timer = { id: number; label: string; total: number; end: number; kind: Kind };
let timers: Timer[] = [];
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
let done: (t: Timer) => void = () => {};

/** What to do when a timer ends (App sets this once). */
export const onTimerDone = (f: (t: Timer) => void) => { done = f; };

export function addTimer(sec: number, label = "", kind: Kind = "timer") {
  const t: Timer = { id: Date.now() + Math.random(), label, total: sec * 1000, end: Date.now() + sec * 1000, kind };
  timers = [...timers, t];
  emit();
  setTimeout(() => { if (timers.some((x) => x.id === t.id)) { timers = timers.filter((x) => x.id !== t.id); emit(); done(t); } }, sec * 1000);
}
export const cancelTimer = (id: number) => { timers = timers.filter((t) => t.id !== id); emit(); };
export const getTimers = () => timers;
export const useTimers = () => useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => timers);

const WORDS: Record<string, number> = { a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, fifteen: 15, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, ninety: 90 };
const UNIT: Record<string, number> = { h: 3600, hr: 3600, hrs: 3600, hour: 3600, hours: 3600, m: 60, min: 60, mins: 60, minute: 60, minutes: 60, s: 1, sec: 1, secs: 1, second: 1, seconds: 1 };

/** "set a timer for 5 minutes", "ten minute timer for the pasta", "timer 1h 30m" → seconds and a label; null if it isn't a timer. */
export function parseTimer(text: string): { sec: number; label: string } | null {
  const t = text.toLowerCase().replace(/[.!?]+$/, "");
  if (!/\b(timer|countdown)\b/.test(t)) return null;
  const sec = seconds(t);
  if (!(sec > 0) || sec > 86400) return null;
  const label = norm(t).match(/\b(?:for|called|named)\s+(?!\d)((?:the |my )?[a-z][a-z ]{0,30})$/)?.[1]?.replace(/^(the|my) /, "").trim() ?? "";
  return { sec: Math.round(sec), label };
}

/** Spelled-out amounts as digits: "half an hour" → "30 minutes", "twenty-five minutes" → "25 minutes". */
const norm = (t: string) => t.replace(/\bhalf an hour\b/g, "30 minutes").replace(/\b(twenty|thirty|forty|fifty)[ -](one|two|three|four|five|six|seven|eight|nine)\b/g, (_, a, b) => String(WORDS[a] + WORDS[b]))
  .replace(/\b([a-z]+)(?=[ -](h|hrs?|hours?|m|mins?|minutes?|s|secs?|seconds?)\b)/g, (w) => (w in WORDS ? String(WORDS[w]) : w));

/** The length of time in a phrase: "ten minutes", "1h 30m", "twenty-five seconds", "half an hour" → seconds (0 if none). */
export function seconds(text: string): number {
  const t = norm(text.toLowerCase());
  let sec = 0;
  for (const m of t.matchAll(/(\d+(?:\.\d+)?)[ -]?(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b/g)) sec += parseFloat(m[1]) * UNIT[m[2]];
  return sec;
}

/** 125 → "2:05", 3725 → "1:02:05". */
export const clock = (s: number) => {
  s = Math.max(0, Math.ceil(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
};

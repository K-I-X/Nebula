// Nebula Code's transcript (app/src-tauri/src/code.rs): kept here, outside the screen, so a turn
// keeps filling in while you're on another screen.
import { useSyncExternalStore } from "react";
import { listen } from "@tauri-apps/api/event";

type Input = Record<string, unknown>;
export type Entry =
  | { k: "user"; text: string; shell?: boolean }
  | { k: "text"; text: string }
  | { k: "tool"; id: string; name: string; input: Input; result?: string; error?: boolean }
  | { k: "perm"; id: number; tool: string; input: Input; decision?: string }
  | { k: "shell"; command: string; lines: { t: string; e?: boolean }[]; code?: number }
  | { k: "done"; ms: number; cost: number | null; error: boolean; text?: string }
  | { k: "note"; text: string; error?: boolean };
export type CodeState = { entries: Entry[]; busy: boolean; since: number; model: string; shell: boolean };

let st: CodeState = { entries: [], busy: false, since: 0, model: "", shell: false };
const subs = new Set<() => void>();
const set = (f: (s: CodeState) => CodeState) => { st = f(st); subs.forEach((s) => s()); };
const add = (e: Entry) => set((s) => ({ ...s, entries: [...s.entries, e] }));
/** Change the newest entry that matches. */
const patch = <T extends Entry>(is: (e: Entry) => e is T, f: (e: T) => T) => set((s) => {
  let i = s.entries.length - 1;
  while (i >= 0 && !is(s.entries[i])) i--;
  if (i < 0) return s;
  const entries = s.entries.slice();
  entries[i] = f(entries[i] as T);
  return { ...s, entries };
});

export const getCode = () => st;
export const useCode = () => useSyncExternalStore((f) => { start(); subs.add(f); return () => { subs.delete(f); }; }, () => st);
export const say = (e: Entry) => add(e);
export const clearCode = () => set((s) => ({ ...s, entries: [] }));
export const setBusy = (busy: boolean) => set((s) => ({ ...s, busy, since: busy && !s.busy ? Date.now() : s.since }));

type Ev = { type: string; [k: string]: unknown };
let started = false;
/** Listen from the first time the screen opens (a session can't start before that), then for good. */
function start() {
  if (started) return;
  started = true;
  listen<Ev>("code", ({ payload: e }) => on(e)).catch(() => { started = false; });
}
function on(e: Ev) {
  switch (e.type) {
    case "init": if (e.model) set((s) => ({ ...s, model: String(e.model) })); break;
    case "busy": setBusy(!!e.busy); break;
    case "text": add({ k: "text", text: String(e.text ?? "") }); break;
    // the same id again (Codex: an item that started and is now updated) changes the line in place
    case "tool": if (st.entries.some((x) => x.k === "tool" && x.id === String(e.id))) patch((x): x is Extract<Entry, { k: "tool" }> => x.k === "tool" && x.id === String(e.id), (x) => ({ ...x, input: (e.input ?? {}) as Input }));
      else add({ k: "tool", id: String(e.id), name: String(e.name), input: (e.input ?? {}) as Input }); break;
    case "result": patch((x): x is Extract<Entry, { k: "tool" }> => x.k === "tool" && x.id === e.id, (x) => ({ ...x, result: String(e.text ?? ""), error: !!e.error })); break;
    case "permission": add({ k: "perm", id: Number(e.id), tool: String(e.tool), input: (e.input ?? {}) as Input }); break;
    case "permission-answer": patch((x): x is Extract<Entry, { k: "perm" }> => x.k === "perm" && x.id === e.id, (x) => ({ ...x, decision: String(e.decision) })); break;
    case "done": add({ k: "done", ms: Number(e.ms ?? 0), cost: typeof e.cost === "number" ? e.cost : null, error: !!e.error, text: e.text ? String(e.text) : undefined }); break;
    case "exit": if (Number(e.code) !== 0 && st.busy) add({ k: "note", text: e.text ? String(e.text) : `exit ${e.code}`, error: true }); break;
    case "shell-start": set((s) => ({ ...s, shell: true, entries: [...s.entries, { k: "shell", command: String(e.command), lines: [] }] })); break;
    case "shell-line": patch((x): x is Extract<Entry, { k: "shell" }> => x.k === "shell" && x.code === undefined, (x) => ({ ...x, lines: [...x.lines.slice(-1999), { t: String(e.text ?? ""), e: !!e.error }] })); break;
    case "shell-end": set((s) => ({ ...s, shell: false })); patch((x): x is Extract<Entry, { k: "shell" }> => x.k === "shell" && x.code === undefined, (x) => ({ ...x, code: Number(e.code) })); break;
  }
}

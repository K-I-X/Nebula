// Nebula Code: Claude Code (or Codex) in a project folder, shown as a terminal. The agent's tool calls appear
// as "● Tool(argument)" lines with their results folded under them, edits as red/green diffs, and
// permission prompts as numbered choices (1 / 2 / 3). "!" runs a command in the folder.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { FolderOpen, RotateCcw, SquareTerminal, TerminalSquare } from "lucide-react";
import { Menu } from "./primitives";
import { md } from "../model";
import { clearCode, say, setBusy, useCode, type Entry } from "../codeStore";
import { S } from "../strings";
import "./code.css";

const C = S.code;
type Mode = "default" | "acceptEdits" | "plan";
const MODES: Mode[] = ["default", "acceptEdits", "plan"];
/** Codex can't stop to ask, so it has no "ask" mode: it edits inside the folder, or plans read-only. */
const CODEX_MODES: Mode[] = ["acceptEdits", "plan"];
type Prefs = { cwd: string; model: string; mode: Mode };
const KEY = "nebula.code";
const loadPrefs = (): Prefs => { try { return { cwd: "", model: "default", mode: "default", ...JSON.parse(localStorage.getItem(KEY) ?? "{}") }; } catch { return { cwd: "", model: "default", mode: "default" }; } };
const GLYPHS = ["·", "✢", "✳", "✶", "✻", "✽", "✻", "✶", "✳", "✢"];
const lines = (t: string) => (t ? t.replace(/\n$/, "").split("\n") : []);
const dur = (ms: number) => { const s = Math.round(ms / 1000); return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`; };

/** A path shown relative to the project folder. */
function rel(p: unknown, cwd: string) {
  const s = String(p ?? "");
  const base = cwd.replace(/[\\/]+$/, "");
  return base && s.toLowerCase().startsWith(base.toLowerCase()) ? s.slice(base.length).replace(/^[\\/]+/, "") || "." : s;
}

function Diff({ edits }: { edits: { old_string?: unknown; new_string?: unknown }[] }) {
  return (
    <div className="cx-diff">
      {edits.slice(0, 8).map((e, i) => (
        <div key={i}>
          {lines(String(e.old_string ?? "")).slice(0, 40).map((l, j) => <p key={`o${j}`} className="del"><b>-</b>{l}</p>)}
          {lines(String(e.new_string ?? "")).slice(0, 40).map((l, j) => <p key={`n${j}`} className="add"><b>+</b>{l}</p>)}
        </div>
      ))}
    </div>
  );
}

function Tool({ e, cwd, open, onToggle }: { e: Extract<Entry, { k: "tool" }>; cwd: string; open: boolean; onToggle: () => void }) {
  const i = e.input as Record<string, unknown>;
  const name = e.name.startsWith("mcp__") ? e.name.split("__").pop()! : e.name;
  const file = rel(i.file_path ?? i.notebook_path, cwd);
  const arg = e.name === "Bash" ? String(i.command ?? "") : ["Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Patch"].includes(e.name) ? file
    : e.name === "Glob" ? String(i.pattern ?? "") : e.name === "Grep" ? `"${i.pattern ?? ""}"${i.path ? ` in ${rel(i.path, cwd)}` : ""}`
    : e.name === "WebFetch" ? String(i.url ?? "") : e.name === "WebSearch" ? String(i.query ?? "") : ["Task", "Agent"].includes(e.name) ? String(i.description ?? "")
    : e.name === "TodoWrite" ? "" : JSON.stringify(i).slice(0, 80);
  const label = e.name === "Edit" || e.name === "MultiEdit" ? "Update" : e.name === "Patch" ? C.patch[String(i.kind)] ?? "Update" : name;
  const out = lines(e.result ?? "");
  let body: React.ReactNode;
  if (e.result === undefined) body = <p className="dim">{C.running}</p>;
  else if (e.error) body = out.slice(0, open ? undefined : 4).map((l, j) => <p key={j} className="err">{l}</p>);
  else if (e.name === "TodoWrite") {
    const todos = (Array.isArray(i.todos) ? i.todos : []) as { content?: string; status?: string }[];
    body = todos.map((t, j) => <p key={j} className={`todo ${t.status}`}>{t.status === "completed" ? "☒" : "☐"} {t.content}</p>);
  } else if (e.name === "Edit") body = <Diff edits={[i]} />;
  else if (e.name === "MultiEdit") body = <Diff edits={(Array.isArray(i.edits) ? i.edits : []) as { old_string?: unknown; new_string?: unknown }[]} />;
  else if (e.name === "Patch") body = <p className="dim">{C.patched[String(i.kind)] ?? C.patched.update}</p>;
  else if (e.name === "Read") body = <p className="dim">{C.read(out.length)}</p>;
  else if (e.name === "Write") body = <><p className="dim">{C.wrote(lines(String(i.content ?? "")).length)}</p>{open && lines(String(i.content ?? "")).map((l, j) => <p key={j}>{l}</p>)}</>;
  else if (e.name === "Glob") body = <p className="dim">{C.found(out.filter(Boolean).length, "file")}</p>;
  else if (e.name === "Grep") body = <p className="dim">{C.found(out.filter(Boolean).length, "line")}</p>;
  else body = out.slice(0, open ? undefined : 5).map((l, j) => <p key={j}>{l}</p>);
  const foldable = e.result !== undefined && !e.error && !["Read", "Glob", "Grep", "TodoWrite", "Edit", "MultiEdit", "Patch"].includes(e.name) && (e.name === "Write" || out.length > 5);
  const errMore = e.error && out.length > 4;
  return (
    <div className={`cx-tool ${e.result === undefined ? "live" : e.error ? "bad" : ""}`}>
      <p className="cx-call"><i aria-hidden>●</i><b>{label}</b>{arg && <span>({arg})</span>}</p>
      <div className="cx-out" onClick={foldable || errMore ? onToggle : undefined} role={foldable || errMore ? "button" : undefined} tabIndex={foldable || errMore ? 0 : undefined}
        onKeyDown={(k) => { if ((foldable || errMore) && (k.key === "Enter" || k.key === " ")) { k.preventDefault(); onToggle(); } }}>
        <span className="cx-elbow" aria-hidden>⎿</span>
        <div>{body}{(foldable || errMore) && <p className="dim">{open ? C.less : C.more(e.name === "Write" ? lines(String(i.content ?? "")).length : out.length - (e.error ? 4 : 5))}</p>}</div>
      </div>
    </div>
  );
}

function Perm({ e, cwd, onAnswer }: { e: Extract<Entry, { k: "perm" }>; cwd: string; onAnswer: (d: string) => void }) {
  const i = e.input as Record<string, unknown>;
  const cmd = e.tool === "Bash";
  const title = C.perm[e.tool] ?? C.permOther(e.tool);
  if (e.decision) return <p className={`cx-answered ${e.decision}`}>{C.answered[e.decision] ?? e.decision}: {e.tool}{cmd ? ` (${i.command})` : i.file_path ? ` (${rel(i.file_path, cwd)})` : ""}</p>;
  return (
    <div className="cx-perm" role="group" aria-label={title}>
      <p className="cx-perm-h">{e.tool}{!cmd && i.file_path ? ` · ${rel(i.file_path, cwd)}` : ""}</p>
      {cmd && <pre className="cx-perm-cmd">{String(i.command ?? "")}</pre>}
      {cmd && !!i.description && <p className="dim">{String(i.description)}</p>}
      {e.tool === "Edit" && <Diff edits={[i]} />}
      {e.tool === "MultiEdit" && <Diff edits={(Array.isArray(i.edits) ? i.edits : []) as { old_string?: unknown; new_string?: unknown }[]} />}
      {e.tool === "Write" && <pre className="cx-perm-cmd">{lines(String(i.content ?? "")).slice(0, 20).join("\n")}</pre>}
      {!["Bash", "Edit", "MultiEdit", "Write"].includes(e.tool) && <pre className="cx-perm-cmd">{JSON.stringify(i, null, 2).slice(0, 1200)}</pre>}
      <p className="cx-perm-q">{title}</p>
      <div className="cx-perm-opts">
        <button type="button" autoFocus onClick={() => onAnswer("allow")}><kbd>1</kbd>{C.yes}</button>
        <button type="button" onClick={() => onAnswer("always")}><kbd>2</kbd>{C.always(e.tool, cmd)}</button>
        <button type="button" onClick={() => onAnswer("deny")}><kbd>3</kbd>{C.no}</button>
      </div>
    </div>
  );
}

export function Code({ onError }: { onError: (t: string) => void }) {
  const c = useCode();
  const [p, setP] = useState<Prefs>(loadPrefs);
  const [text, setText] = useState("");
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [frame, setFrame] = useState(0);
  const hist = useRef<string[]>([]);
  const hIdx = useRef(-1);
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const stick = useRef(true);

  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify(p)); } catch { /* private mode */ } }, [p]);
  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    if (!c.busy && !c.shell) return;
    const t = setInterval(() => setFrame((f) => f + 1), 120);
    return () => clearInterval(t);
  }, [c.busy, c.shell]);
  useEffect(() => { const s = scroller.current; if (s && stick.current) s.scrollTop = s.scrollHeight; }, [c.entries, c.busy, frame]);

  const pending = [...c.entries].reverse().find((e): e is Extract<Entry, { k: "perm" }> => e.k === "perm" && !e.decision);
  const answer = (d: string) => { if (pending) invoke("code_answer", { id: pending.id, decision: d }).catch((e) => onError(String(e))); if (d === "deny") input.current?.focus(); };
  const note = (t: string, error = false) => say({ k: "note", text: t, error });
  const pick = () => invoke<string | null>("pick_folder").then((f) => { if (f) { setP((x) => ({ ...x, cwd: f })); invoke("code_clear").catch(() => {}); } }).catch((e) => onError(String(e)));
  const codex = p.model === "codex";
  const mode: Mode = codex && p.mode === "default" ? "acceptEdits" : p.mode;
  const cycle = () => setP((x) => { const m = x.model === "codex" ? CODEX_MODES : MODES; return { ...x, mode: m[(m.indexOf(x.mode) + 1) % m.length] }; });
  const setModel = (v: string) => {
    if (!C.models[v]) return;
    if ((v === "codex") !== codex && c.entries.length) note(C.switched(C.models[v]));
    setP((x) => ({ ...x, model: v }));
  };
  const terminal = () => {
    if (!p.cwd) { note(C.noFolder, true); pick(); return; }
    invoke("code_terminal", { cwd: p.cwd, model: p.model, mode }).then(() => { setBusy(false); note(C.inTerminal); }).catch((e) => note(String(e), true));
  };
  const stop = () => { if (!c.busy && !c.shell) return; invoke("code_stop").catch(() => {}); setBusy(false); note(C.interrupted); };

  function slash(t: string) {
    const [cmd, arg = ""] = t.split(/\s+/, 2);
    switch (cmd.toLowerCase()) {
      case "/clear": case "/new": invoke("code_clear").catch(() => {}); clearCode(); note(C.cleared); return;
      case "/help": note(C.help); return;
      case "/folder": case "/cd": case "/open": pick(); return;
      case "/model": if (C.models[arg]) setModel(arg); else note(C.help); return;
      case "/terminal": case "/term": terminal(); return;
      case "/mode": { const m = ({ ask: "default", edits: "acceptEdits", plan: "plan" } as Record<string, Mode>)[arg]; if (m) setP((x) => ({ ...x, mode: m })); else cycle(); return; }
      case "/plan": setP((x) => ({ ...x, mode: "plan" })); return;
      default: note(C.unknown(cmd), true);
    }
  }

  function submit() {
    const t = text.trim();
    if (!t) return;
    hist.current = [t, ...hist.current.filter((h) => h !== t)].slice(0, 100); hIdx.current = -1;
    setText(""); stick.current = true;
    if (t.startsWith("/")) return slash(t);
    if (!p.cwd) { note(C.noFolder, true); pick(); return; }
    if (t.startsWith("!")) {
      const cmd = t.slice(1).trim();
      if (cmd) invoke("code_shell", { command: cmd, cwd: p.cwd }).catch((e) => note(String(e), true));
      return;
    }
    say({ k: "user", text: t });
    setBusy(true);
    invoke("code_send", { text: t, cwd: p.cwd, model: p.model, mode }).catch((e) => { setBusy(false); note(String(e), true); });
  }

  function onKey(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); return; }
    if (e.key === "Tab" && e.shiftKey) { e.preventDefault(); cycle(); return; }
    if (e.key === "Escape") { e.preventDefault(); stop(); return; }
    const ta = e.currentTarget;
    if (e.key === "ArrowUp" && !ta.value.slice(0, ta.selectionStart).includes("\n") && hist.current.length) {
      e.preventDefault(); hIdx.current = Math.min(hIdx.current + 1, hist.current.length - 1); setText(hist.current[hIdx.current]);
    } else if (e.key === "ArrowDown" && hIdx.current >= 0 && !ta.value.slice(ta.selectionEnd).includes("\n")) {
      e.preventDefault(); hIdx.current -= 1; setText(hIdx.current < 0 ? "" : hist.current[hIdx.current]);
    }
  }
  // 1 / 2 / 3 answer a permission prompt, as long as you aren't typing
  useEffect(() => {
    if (!pending) return;
    const k = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || ((e.target as HTMLElement)?.tagName === "TEXTAREA" && text)) return;
      const d = ({ "1": "allow", "2": "always", "3": "deny" } as Record<string, string>)[e.key];
      if (d) { e.preventDefault(); answer(d); }
      if (e.key === "Escape") { e.preventDefault(); answer("deny"); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });

  const shellMode = text.startsWith("!");
  const verb = C.working[Math.floor(c.since / 1000) % C.working.length];
  return (
    <main className="cx" aria-label={C.nav}>
      <header className="cx-head">
        <SquareTerminal size={18} aria-hidden />
        <span className="cx-title">{C.title}</span>
        <button type="button" className="cx-folder" onClick={pick} title={p.cwd ? C.change : C.pick}><FolderOpen size={14} aria-hidden /><span>{p.cwd || C.pick}</span></button>
        <span className="grow" />
        <Menu label={C.model} value={p.model} up={false} items={Object.keys(C.models).map((value) => ({ value, label: C.models[value] }))} onPick={setModel} />
        <button type="button" className="icon-btn" aria-label={C.terminal} title={C.terminal} onClick={terminal}><TerminalSquare size={15} aria-hidden /></button>
        <button type="button" className="icon-btn" aria-label={C.clear} title={C.clear} onClick={() => slash("/clear")}><RotateCcw size={15} aria-hidden /></button>
      </header>

      <div className="cx-scroll" ref={scroller} onScroll={(e) => { const s = e.currentTarget; stick.current = s.scrollHeight - s.scrollTop - s.clientHeight < 40; }} aria-live="polite">
        <div className="cx-welcome">
          <p className="cx-hello"><span aria-hidden>✻</span> {C.welcome}{codex && <em> · {C.models.codex}</em>}</p>
          <p className="dim">cwd: {p.cwd || "—"}{c.model && ` · ${c.model}`}</p>
          <ul>{C.tips.map((t) => <li key={t}>{t}</li>)}</ul>
        </div>
        {c.entries.map((e, n) => {
          switch (e.k) {
            case "user": return <p key={n} className="cx-user"><span aria-hidden>&gt;</span>{e.text}</p>;
            case "text": return <div key={n} className="cx-text"><i aria-hidden>●</i><div className="md">{md(e.text)}</div></div>;
            case "tool": return <Tool key={n} e={e} cwd={p.cwd} open={open.has(n)} onToggle={() => setOpen((o) => { const x = new Set(o); if (x.has(n)) x.delete(n); else x.add(n); return x; })} />;
            case "perm": return <Perm key={n} e={e} cwd={p.cwd} onAnswer={answer} />;
            case "shell": return (
              <div key={n} className="cx-shell">
                <p className="cx-user bang"><span aria-hidden>!</span>{e.command}</p>
                <div className="cx-out"><span className="cx-elbow" aria-hidden>⎿</span><div>{e.lines.map((l, j) => <p key={j} className={l.e ? "err" : ""}>{l.t}</p>)}{e.code !== undefined && e.code !== 0 && <p className="err">{C.exit(e.code)}</p>}</div></div>
              </div>
            );
            case "done": return <p key={n} className={`cx-done ${e.error ? "bad" : ""}`}>{e.error && e.text ? e.text : <><span aria-hidden>✻ </span>{C.done(dur(e.ms), e.cost ? ` · $${e.cost.toFixed(3)}` : "")}</>}</p>;
            case "note": return <p key={n} className={`cx-note ${e.error ? "bad" : ""}`}>{e.text}</p>;
          }
        })}
        {(c.busy || c.shell) && !pending && (
          <p className="cx-spin"><span aria-hidden>{GLYPHS[frame % GLYPHS.length]}</span>{c.shell ? C.running : `${verb}…`}<em>({dur(Date.now() - (c.since || Date.now()))} · {C.escStop})</em></p>
        )}
      </div>

      <div className={`cx-input ${shellMode ? "bang" : ""}`}>
        <span className="cx-prompt" aria-hidden>{shellMode ? "!" : ">"}</span>
        <textarea ref={input} rows={Math.min(8, Math.max(1, text.split("\n").length))} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey}
          placeholder={shellMode ? C.shellPlaceholder : C.placeholder} aria-label={C.placeholder} spellCheck={false} />
      </div>
      <p className="cx-foot">
        <span className={`cx-mode ${mode}`}>{shellMode ? C.shellMode : <>{(codex ? C.codexModes : C.modes)[mode]} <em>{C.cycle}</em></>}</span>
        <span className="dim">{C.keys}</span>
      </p>
    </main>
  );
}

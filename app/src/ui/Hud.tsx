// The HUD: a small always-on-top window (label "hud") with Nebula's status, the latest step or reply,
// approval buttons when one is waiting, and its own task box with a mute button.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { ArrowUp, Maximize2, Mic, MicOff, X } from "lucide-react";
import { describe, type Ev, type Step } from "../model";
import { greeting } from "../jarvis";
import { Mark } from "./Mark";
import { S } from "../strings";
import type { MicState } from "../App";

const H = S.hud;

export function Hud() {
  const [state, setState] = useState("idle");
  const [line, setLine] = useState("");
  const [ask, setAsk] = useState<{ id: number; action: string } | null>(null);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const run = useRef("");

  const [mic, setMic] = useState<MicState>({ on: false, listening: false, error: "" });
  const toggleMic = () => invoke<MicState>("set_wake", { on: !mic.on }).then(setMic).catch((e) => setNote(String(e)));

  useEffect(() => {
    document.documentElement.classList.add("hud-page");
    const un1 = listen<Ev>("run-event", ({ payload: e }) => {
      if (e.type === "start") { run.current = e.id; setState("running"); setLine(e.task); setAsk(null); return; }
      if (e.run !== run.current && run.current) return;
      if (e.type === "state") { setState(e.state); if (e.state !== "running") setAsk(null); }
      if (e.type === "step") setLine(describe(e as unknown as Step));
      if (e.type === "text") setLine(String(e.text ?? ""));
      if (e.type === "approval") setAsk({ id: e.id, action: String(e.action ?? "") });
      if (e.type === "approval-answer") setAsk(null);
    });
    invoke<MicState>("wake_state").then(setMic).catch(() => {});
    const un2 = listen<MicState>("wake", ({ payload }) => setMic(payload));
    return () => { un1.then((f) => f()); un2.then((f) => f()); };
  }, []);

  async function send() {
    const t = text.trim();
    if (!t) return;
    setNote("");
    try {
      if (state === "waiting") await invoke("send_message", { text: t });
      else setNote((await invoke<string>("queue_task", { text: t })) === "queued" ? H.queued : "");
      setText("");
    } catch (e) { setNote(String(e)); }
  }
  const answer = (decision: "approve" | "deny") => ask && invoke("answer_approval", { id: ask.id, decision }).catch((e) => setNote(String(e)));

  const label = ask ? S.run.needsApproval : state === "idle" ? H.ready : S.state[state] ?? state;
  return (
    <div className={`hud ${ask ? "asking" : state}`}>
      <div className="hud-head" data-tauri-drag-region>
        <Mark size={18} />
        <span className="hud-state" data-tauri-drag-region><span className={`dot ${ask ? "ask" : state === "running" ? "live" : state === "failed" ? "bad" : ""}`} aria-hidden />{label}</span>
        <button type="button" className="icon-btn" aria-label={H.open} title={H.open} onClick={() => invoke("show_main")}><Maximize2 size={14} aria-hidden /></button>
        <button type="button" className="icon-btn" aria-label={H.hide} title={H.hide} onClick={() => getCurrentWindow().hide()}><X size={14} aria-hidden /></button>
      </div>
      <p className="hud-line" title={line} aria-live="polite">{ask ? ask.action : line || greeting()}</p>
      {ask ? (
        <div className="hud-ask">
          <button type="button" className="btn primary sm" onClick={() => answer("approve")}>{S.approval.approve}</button>
          <button type="button" className="btn sm" onClick={() => answer("deny")}>{S.approval.deny}</button>
        </div>
      ) : (
        <div className="hud-box">
          <button type="button" className={`icon-btn ${mic.on ? "mic-on" : ""}`} aria-pressed={mic.on} aria-label={mic.on ? S.jarvis.muteTip : S.jarvis.unmuteTip} title={mic.on ? S.jarvis.muteTip : S.jarvis.unmuteTip} onClick={toggleMic}>{mic.on ? <Mic size={16} aria-hidden /> : <MicOff size={16} aria-hidden />}</button>
          <input ref={input} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") send(); }}
            placeholder={state === "waiting" ? S.composer.replyPlaceholder : state === "running" ? H.next : H.placeholder} aria-label={H.placeholder} />
          <button type="button" className="icon-btn" aria-label={S.composer.send} disabled={!text.trim()} onClick={send}><ArrowUp size={16} aria-hidden /></button>
        </div>
      )}
      {(note || mic.error) && <p className="hud-note" role="status">{note || mic.error}</p>}
    </div>
  );
}

// The Jarvis Dot (window "dot", app/src-tauri/src/dot.rs): a floating orb on top of every window.
// Click it open to type or Call; on a call the microphone is open and Nebula answers out loud.
// When Nebula calls you it rings here with Answer / Decline. All the work happens in the main window:
// this window only shows the call and passes what you type on as if you'd said it.
import { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { emitTo, listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { ArrowUp, ChevronDown, Maximize2, Mic, MicOff, Phone, PhoneOff, X } from "lucide-react";
import { describe, type Ev, type Step } from "../model";
import { greeting } from "../jarvis";
import { S } from "../strings";
import type { MicState } from "../App";
import "./dot.css";

const D = S.dot;
export type Call = { on: boolean; since: number; ringing: string | null; missed: string | null };
const mmss = (ms: number) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };

/** The core: a glowing sphere in turning rings; how it moves says what Nebula is doing. */
function Orb({ mode }: { mode: string }) {
  return (
    <span className={`dot-core ${mode}`} aria-hidden>
      <i className="w w1" /><i className="w w2" /><i className="w w3" />
      <svg viewBox="0 0 100 100">
        <circle className="r0" cx="50" cy="50" r="47" />
        <circle className="r1" cx="50" cy="50" r="41" />
        <circle className="r2" cx="50" cy="50" r="35" />
      </svg>
      <b className="ball" />
    </span>
  );
}

export function Dot({ startOpen = false }: { startOpen?: boolean }) {
  const [call, setCall] = useState<Call>({ on: false, since: 0, ringing: null, missed: null });
  const [open, setOpen] = useState(startOpen);
  const [state, setState] = useState("idle");
  const [ask, setAsk] = useState<{ id: number; action: string } | null>(null);
  const [you, setYou] = useState("");
  const [neb, setNeb] = useState("");
  const [speaking, setSpeaking] = useState(false);
  const [mic, setMic] = useState<MicState>({ on: false, listening: false, error: "" });
  const [text, setText] = useState("");
  const [now, setNow] = useState(Date.now());
  const run = useRef("");
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const hushTimer = useRef(0);
  const onCall = useRef(false);

  useEffect(() => {
    document.documentElement.classList.add("dot-page");
    invoke<Call>("call_state").then(setCall).catch(() => {});
    invoke<MicState>("wake_state").then(setMic).catch(() => {});
    const uns = [
      listen<Call>("call", ({ payload }) => {
        if (payload.on && !onCall.current) setYou(""); // a fresh call starts with a clean transcript
        onCall.current = payload.on;
        setCall(payload);
        if (!payload.on && !payload.ringing) setOpen(false);
      }),
      listen<MicState>("wake", ({ payload }) => setMic(payload)),
      listen<string>("heard", ({ payload }) => setYou(payload)),
      listen<number>("jarvis-speaking", ({ payload: ms }) => {
        clearTimeout(hushTimer.current);
        setSpeaking(ms > 0);
        if (ms > 0) hushTimer.current = window.setTimeout(() => setSpeaking(false), ms);
      }),
      listen<Ev>("run-event", ({ payload: e }) => {
        if (e.type === "start") { run.current = e.id; setState("running"); setNeb(""); setAsk(null); return; }
        if (e.run !== run.current && run.current) return;
        if (e.type === "state") { setState(e.state); if (e.state !== "running") setAsk(null); }
        if (e.type === "step") setNeb(describe(e as unknown as Step));
        if (e.type === "text") setNeb(String(e.text ?? ""));
        if (e.type === "approval") setAsk({ id: e.id, action: String(e.action ?? "") });
        if (e.type === "approval-answer") setAsk(null);
      }),
    ];
    return () => uns.forEach((u) => u.then((f) => f()));
  }, []);
  useEffect(() => {
    if (!call.on) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [call.on]);

  const big = call.on || !!call.ringing || open;
  const mode = call.ringing ? "ringing" : ask ? "asking" : speaking ? "speaking" : state === "running" ? "working" : call.on && mic.on ? "listening" : "idle";

  const expand = (on: boolean) => { setOpen(on); invoke("dot_expand", { big: on }).catch(() => {}); };
  // the orb: a drag moves the window, a click opens the card
  const down = (e: React.PointerEvent) => { drag.current = { x: e.screenX, y: e.screenY, moved: false }; };
  const move = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d || d.moved || e.buttons !== 1 || Math.hypot(e.screenX - d.x, e.screenY - d.y) < 4) return;
    d.moved = true;
    getCurrentWindow().startDragging().catch(() => {});
  };
  const up = () => { const d = drag.current; drag.current = null; if (d && !d.moved) expand(true); };

  async function send() {
    const t = text.trim();
    if (!t) return;
    setText(""); setYou(t);
    await emitTo("main", "heard", t).catch(() => {});
  }
  const answerAsk = (decision: "approve" | "deny") => ask && invoke("answer_approval", { id: ask.id, decision }).catch(() => {});

  if (!big) {
    return (
      <div className={`jdot ${mode}`}>
        <button type="button" className="dot-orb" aria-label={D.orb} title={call.missed ? `${D.missedTitle}: ${call.missed}` : D.orb}
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onContextMenu={(e) => e.preventDefault()}>
          <Orb mode={mode} />
          {call.missed && <i className="dot-badge" aria-label={D.missedTitle} />}
        </button>
      </div>
    );
  }

  const status = call.ringing ? D.calling : call.on ? D.onCall : call.missed ? D.missedTitle : state === "idle" ? D.idle : S.state[state] ?? state;
  const live = mode === "speaking" ? D.speaking : mode === "working" ? D.working : mode === "listening" ? D.listening : "";
  return (
    <div className={`jdot big ${mode}`}>
      <section className="dot-card" aria-label={D.title}>
        <header className="dot-head" data-tauri-drag-region>
          <span className="dot-name" data-tauri-drag-region>{D.title}</span>
          <span className={`dot-status ${mode}`} data-tauri-drag-region>{status}{call.on && <b>{mmss(now - call.since)}</b>}</span>
          <button type="button" className="dot-ib" aria-label={D.open} title={D.open} onClick={() => invoke("show_main")}><Maximize2 size={14} aria-hidden /></button>
          {!call.on && !call.ringing && <button type="button" className="dot-ib" aria-label={D.collapse} title={D.collapse} onClick={() => expand(false)}><ChevronDown size={16} aria-hidden /></button>}
          {!call.on && !call.ringing && <button type="button" className="dot-ib" aria-label={D.hide} title={D.hide} onClick={() => invoke("dot_show", { on: false })}><X size={14} aria-hidden /></button>}
        </header>

        <div className="dot-stage"><Orb mode={mode} /></div>

        <div className="dot-words" aria-live="polite">
          {call.ringing ? <>
            <p className="dot-big">{D.callingLine}</p>
            <p className="dot-sub">{call.ringing}</p>
          </> : call.on ? <>
            {you && <p className="dot-line you"><span>{D.you}</span>{you}</p>}
            {(ask || neb) && <p className="dot-line neb"><span>{D.neb}</span>{ask ? ask.action : neb}</p>}
            {!you && !neb && !ask && <p className="dot-sub">{greeting()}</p>}
            {live && <p className="dot-live">{live}</p>}
          </> : call.missed ? <>
            <p className="dot-big">{D.missedTitle}</p>
            <p className="dot-sub">{call.missed}</p>
          </> : <>
            <p className="dot-big">{greeting()}</p>
            <p className="dot-sub">{ask ? ask.action : neb || D.hint}</p>
          </>}
          {mic.error && (call.on || !call.ringing) && <p className="dot-err" role="status">{mic.error}</p>}
        </div>

        {ask && !call.ringing && (
          <div className="dot-ask">
            <button type="button" className="dot-btn ok" onClick={() => answerAsk("approve")}>{S.approval.approve}</button>
            <button type="button" className="dot-btn" onClick={() => answerAsk("deny")}>{S.approval.deny}</button>
          </div>
        )}

        {call.ringing ? (
          <div className="dot-calls">
            <button type="button" className="dot-round end" aria-label={D.decline} onClick={() => invoke("call_decline")}><PhoneOff size={22} aria-hidden /><span>{D.decline}</span></button>
            <button type="button" className="dot-round answer" aria-label={D.answer} onClick={() => invoke("call_answer")}><Phone size={22} aria-hidden /><span>{D.answer}</span></button>
          </div>
        ) : call.on ? (
          <div className="dot-calls">
            <button type="button" className={`dot-round ${mic.on ? "" : "off"}`} aria-pressed={!mic.on} aria-label={mic.on ? D.mute : D.unmute}
              onClick={() => invoke<MicState>("set_wake", { on: !mic.on }).then(setMic).catch(() => {})}>
              {mic.on ? <Mic size={22} aria-hidden /> : <MicOff size={22} aria-hidden />}<span>{mic.on ? D.mute : D.unmute}</span>
            </button>
            <button type="button" className="dot-round end" aria-label={D.end} onClick={() => invoke("call_end")}><PhoneOff size={22} aria-hidden /><span>{D.end}</span></button>
          </div>
        ) : (
          <div className="dot-foot">
            <div className="dot-box">
              <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") send(); }} placeholder={D.placeholder} aria-label={D.placeholder} />
              <button type="button" className="dot-ib" aria-label={S.composer.send} disabled={!text.trim()} onClick={send}><ArrowUp size={16} aria-hidden /></button>
            </div>
            <button type="button" className="dot-round answer" aria-label={call.missed ? D.callBack : D.call} title={D.callTip} onClick={() => invoke("call_start")}><Phone size={22} aria-hidden /><span>{call.missed ? D.callBack : D.call}</span></button>
          </div>
        )}
      </section>
    </div>
  );
}

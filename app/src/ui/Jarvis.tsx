// The Jarvis section: Nebula's voice assistant as a HUD. Left: time, system and agent readouts and the
// voice switches. Centre: the core (its rings show what Nebula is doing), the talk button, the transcript
// and the command bar. Right: routines, memory, knowledge and phone, then the queue.
import { useEffect, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { ArrowUp, FolderPlus, LoaderCircle, Mic, Play, Square, Volume2, X } from "lucide-react";
import { describe, live, type Brain, type Item, type Step, type View } from "../model";
import { Menu, Switch } from "./primitives";
import { agentItems, type Agent } from "./options";
import { say } from "../jarvis";
import { Dust, Sphere } from "./Sphere";
import { S } from "../strings";

const T = S.settings;
const J = S.jv;
type Routine = { name: string; task: string; at: string };
type Wake = { on: boolean; listening: boolean; error: string };
type Phone = { on: boolean; url?: string | null; code?: string | null };
type Stats = { cpu: number | null; mem: { pct: number; used: number; total: number } | null };
type Tab = "routines" | "memory" | "knowledge" | "phone";

function Panel({ n, title, children, className = "", aside }: { n: number; title: string; children: ReactNode; className?: string; aside?: ReactNode }) {
  return (
    <section className={`jv-panel ${className}`} aria-label={title} style={{ "--i": n } as CSSProperties}>
      <header className="jv-panel-head"><span className="jv-idx" aria-hidden>{String(n).padStart(2, "0")}</span><h2>{title}</h2>{aside}</header>
      {children}
    </section>
  );
}

function Meter({ label, pct, value }: { label: string; pct: number | null; value: string }) {
  return (
    <div className="jv-meter">
      <div className="jv-meter-row"><span>{label}</span><b>{value}</b></div>
      <div className="jv-bar" role="meter" aria-label={label} aria-valuenow={pct ?? 0} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct ?? 0}%` }} /></div>
    </div>
  );
}

/** A small live graph of the last readings (0..100). */
function Spark({ data }: { data: number[] }) {
  if (data.length < 2) return <svg className="jv-spark" aria-hidden />;
  const line = data.map((v, i) => `${(i / (data.length - 1)) * 100},${24 - (v / 100) * 22}`).join(" ");
  return (
    <svg className="jv-spark" viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden>
      <polygon points={`0,24 ${line} 100,24`} /><polyline points={line} />
    </svg>
  );
}
const HIST = 40;

/** The core: an arc reactor of rings (a degree scale, a turning text ring, gold arcs, a ring of
 *  coils) around the neural sphere. Speed and colour follow what Nebula is doing. */
function Reactor({ mode }: { mode: string }) {
  return (
    <div className={`jv-core ${mode}`} aria-hidden>
      <div className="jv-sweep" />
      <svg viewBox="0 0 400 400">
        <defs><path id="jv-ring-path" d="M200,200 m-178,0 a178,178 0 1,1 356,0 a178,178 0 1,1 -356,0" /></defs>
        <g className="ring-text"><text><textPath href="#jv-ring-path" textLength="1110" lengthAdjust="spacing">{J.ring}</textPath></text></g>
        <g className="ring-ticks">
          {Array.from({ length: 72 }, (_, i) => <line key={i} x1="200" y1={i % 6 ? 36 : 28} x2="200" y2="44" className={i % 6 ? "" : "major"} transform={`rotate(${i * 5} 200 200)`} />)}
        </g>
        <circle className="ring arc" cx="200" cy="200" r="152" />
        <circle className="ring gold" cx="200" cy="200" r="142" />
        <circle className="ring dash" cx="200" cy="200" r="132" />
        <circle className="ring coil" cx="200" cy="200" r="114" />
        <circle className="ring coil-in" cx="200" cy="200" r="98" />
        <circle className="ring inner" cx="200" cy="200" r="90" />
      </svg>
      <Sphere mode={mode} />
    </div>
  );
}

export function Jarvis({ agent, brain, view, queue, listening, inputRef, onTalk, onStop, onAgent, onJarvis, onError }: {
  agent: Agent; brain: Brain; view: View; queue: string[]; listening: boolean; inputRef: RefObject<HTMLInputElement | null>;
  onTalk: () => void; onStop: () => void; onAgent: (a: Agent) => void; onJarvis: (on: boolean) => void; onError: (t: string) => void;
}) {
  const [now, setNow] = useState(new Date());
  const [stats, setStats] = useState<Stats>({ cpu: null, mem: null });
  const [speaking, setSpeaking] = useState(false);
  const [hist, setHist] = useState<{ cpu: number[]; mem: number[] }>({ cpu: [], mem: [] });
  const [conf, setConf] = useState<{ jarvis: boolean; hud: boolean } | null>(null);
  const [wake, setWake] = useState<Wake>({ on: false, listening: false, error: "" });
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

  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    const poll = () => invoke<Stats>("system_stats").then((st) => {
      setStats(st);
      setHist((h) => ({ cpu: [...h.cpu, st.cpu ?? 0].slice(-HIST), mem: [...h.mem, st.mem?.pct ?? 0].slice(-HIST) }));
    }).catch(() => {});
    poll();
    const p = setInterval(poll, 2000);
    invoke<{ jarvis: boolean; hud: boolean }>("get_settings").then((c) => setConf({ jarvis: c.jarvis, hud: c.hud })).catch(err);
    invoke<Wake>("wake_state").then(setWake).catch(() => {});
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
      listen<Wake>("wake", ({ payload }) => setWake(payload)),
      listen<Routine[]>("routines", ({ payload }) => setRoutines(payload)),
      listen<string[]>("memory", ({ payload }) => setMemory(payload)),
      listen<string[]>("knowledge", ({ payload }) => setFolders(payload)),
    ];
    return () => { clearInterval(t); clearInterval(p); clearTimeout(quiet); uns.forEach((u) => u.then((f) => f())); };
  }, []);

  const ask = live(view.state) ? view.items.find((a): a is Extract<Item, { k: "approval" }> => a.k === "approval" && !a.decision) : undefined;
  const mode = ask ? "asking" : listening ? "listening" : speaking ? "speaking" : view.state === "running" ? "thinking" : view.state === "failed" ? "failed" : view.state === "waiting" || view.state === "done" ? "done" : "idle";
  const ready = brain.state === "ready";
  const lines = view.items.slice(-10).map((it, i) => {
    if (it.k === "step") return <p key={i} className="jv-line jv-step">{describe(it as Step, view.names)}</p>;
    if (it.k === "approval") return <p key={i} className="jv-line warn">{J.approvalLine(it.action)}</p>;
    return <p key={i} className={`jv-line ${it.role}`}><span className="who">{it.role === "user" ? J.you : it.role === "agent" ? J.nebula : ""}</span>{it.text}</p>;
  });

  async function send() {
    const t = text.trim();
    if (!t) return;
    try {
      if (view.state === "waiting") await invoke("send_message", { text: t });
      else await invoke<string>("queue_task", { text: t });
      setText("");
    } catch (e) { err(e); }
  }
  const setConfKey = (key: "jarvis" | "hud", v: boolean) => {
    if (!conf) return;
    setConf({ ...conf, [key]: v });
    const done = key === "hud" ? invoke("hud_show", { on: v }) : invoke("set_setting", { key, value: v }).then(() => onJarvis(v));
    done.catch((e) => { setConf(conf); err(e); });
  };
  const hear = () => { setVoice("loading"); say(S.jarvis.sample).then(() => setVoice("ready")).catch((e) => { setVoice("ready"); err(e); }); };
  const saveRoutine = () => invoke("save_routine", { name: draft.name, task: draft.task, at: draft.at }).then(() => setDraft({ name: "", task: "", at: "" })).catch(err);
  const addFact = () => { const f = fact.trim(); if (f) invoke("add_memory", { fact: f }).then(() => setFact("")).catch(err); };

  return (
    <main className="jv" aria-label={J.title} onMouseMove={(e) => {
      // the HUD leans a little toward the pointer
      const r = e.currentTarget.getBoundingClientRect(), st = e.currentTarget.style;
      st.setProperty("--mx", (((e.clientX - r.left) / r.width) * 2 - 1).toFixed(3));
      st.setProperty("--my", (((e.clientY - r.top) / r.height) * 2 - 1).toFixed(3));
    }} onMouseLeave={(e) => { e.currentTarget.style.setProperty("--mx", "0"); e.currentTarget.style.setProperty("--my", "0"); }}>
      <Dust />
      <div className="jv-boot" aria-hidden>{J.boot.map((l, i) => <p key={l} style={{ "--i": i } as CSSProperties}>{i === J.boot.length - 1 ? `[ ${l} ]` : `› ${l} ... ok`}</p>)}</div>
      <header className="jv-top">
        <h1><span>NEBULA</span> <em>// {J.title}</em></h1>
        <span className="jv-ticker" aria-hidden>{ready ? J.nominal : J.degraded} · {now.toLocaleDateString([], { day: "2-digit", month: "short", year: "numeric" })} · {now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
        <span className="jv-top-state"><i className={`jv-led ${ready ? "ok" : "bad"}`} aria-hidden />{ready ? J.online : J.offline}</span>
      </header>

      <div className="jv-grid">
        <div className="jv-col">
          <Panel n={1} title={J.time}>
            <p className="jv-clock">{now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</p>
            <p className="jv-date">{now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}</p>
          </Panel>
          <Panel n={2} title={J.system}>
            <Meter label={J.cpu} pct={stats.cpu} value={stats.cpu == null ? "—" : `${stats.cpu}%`} />
            <Spark data={hist.cpu} />
            <Meter label={J.memory} pct={stats.mem?.pct ?? null} value={stats.mem ? J.gb(stats.mem.used, stats.mem.total) : "—"} />
            <Spark data={hist.mem} />
          </Panel>
          <Panel n={3} title={J.agent}>
            <Menu label={S.controls.agent} value={agent} items={agentItems()} up={false} disabled={live(view.state)} onPick={(v) => onAgent(v as Agent)} />
            <p className="jv-note">{brain.text}</p>
          </Panel>
          <Panel n={4} title={J.voice}>
            {conf && <>
              <label className="jv-toggle"><span>{T.jarvis}</span><Switch label={T.jarvis} on={conf.jarvis} onChange={(v) => setConfKey("jarvis", v)} /></label>
              <label className="jv-toggle"><span>{T.wake}</span><Switch label={T.wake} on={wake.on} onChange={(v) => invoke<Wake>("set_wake", { on: v }).then(setWake).catch(err)} /></label>
              <label className="jv-toggle"><span>{T.hud}</span><Switch label={T.hud} on={conf.hud} onChange={(v) => setConfKey("hud", v)} /></label>
            </>}
            {wake.error && <p className="jv-note warn">{wake.error}</p>}
            <button type="button" className="jv-btn" disabled={voice === "loading" || !conf?.jarvis} onClick={hear}>
              {voice === "loading" ? <LoaderCircle size={14} className="spin" aria-hidden /> : <Volume2 size={14} aria-hidden />}{T.hearIt}
            </button>
            {voice === "missing" && <p className="jv-note">{T.voiceDownload}</p>}
          </Panel>
        </div>

        <div className="jv-center">
          <div className="jv-reactor">
          <div className="jv-reactor-wrap">
            <Reactor mode={mode} />
            <div className="jv-callout tl" aria-hidden><span>{J.cpu} {J.load}</span><b>{stats.cpu == null ? "—" : `${stats.cpu}%`}</b></div>
            <div className="jv-callout tr" aria-hidden><span>{J.memory}</span><b>{stats.mem ? `${stats.mem.pct}%` : "—"}</b></div>
            <div className="jv-callout bl" aria-hidden><span>{J.link}</span><b>{agentItems().find((a) => a.value === agent)?.label ?? agent}</b></div>
            <div className="jv-callout br" aria-hidden><span>{J.voice}</span><b>{J.voiceName}</b></div>
          </div>
          <p className="jv-word" key={mode} data-text="NEBULA" aria-hidden>NEBULA</p>
          <p className={`jv-mode ${mode}`} aria-live="polite"><i aria-hidden />{J.modes[mode]}</p>
          <div className={`jv-eq ${mode}`} aria-hidden>{Array.from({ length: 28 }, (_, i) => <i key={i} style={{ "--i": i } as CSSProperties} />)}</div>
          {wake.on && wake.listening && mode === "idle" && <p className="jv-hint">{J.sayWake}</p>}
          {ask ? (
            <div className="jv-ask" role="alert">
              <p>{ask.action}</p>
              {ask.where && <p className="jv-note">{ask.where}</p>}
              <div className="jv-row">
                <button type="button" className="jv-btn primary" onClick={() => invoke("answer_approval", { id: ask.id, decision: "approve" }).catch(err)}>{S.approval.approve}</button>
                <button type="button" className="jv-btn" onClick={() => invoke("answer_approval", { id: ask.id, decision: "deny" }).catch(err)}>{S.approval.deny}</button>
              </div>
            </div>
          ) : (
            <div className="jv-row center">
              <button type="button" className={`jv-talk ${listening ? "on" : ""}`} onClick={onTalk} disabled={!ready} aria-label={S.jarvis.talkTip}><Mic size={22} aria-hidden /></button>
              {view.state === "running" && <button type="button" className="jv-btn danger" onClick={onStop}><Square size={12} fill="currentColor" aria-hidden />{S.run.stop}</button>}
            </div>
          )}
          </div>
          <div className="jv-convo">
          <div className="jv-transcript" aria-live="polite">{lines.length ? lines : <p className="jv-line info">{J.empty}</p>}</div>
          <div className="jv-command">
            <span className="jv-prompt" aria-hidden>›</span>
            <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") send(); }}
              placeholder={view.state === "waiting" ? J.replyPlaceholder : view.state === "running" ? J.nextPlaceholder : J.placeholder} aria-label={J.placeholder} disabled={!ready} />
            <button type="button" className="jv-icon" aria-label={S.composer.send} disabled={!text.trim() || !ready} onClick={send}><ArrowUp size={16} aria-hidden /></button>
          </div>
          <p className="jv-hint">{J.keys(S.jarvis.talkKeys, S.hotkey)}</p>
          </div>
        </div>

        <div className="jv-col">
          <Panel n={5} title={J.modules} className="jv-tabs-panel">
            <div className="jv-tabs" role="tablist" aria-label={J.modules}>
              {(["routines", "memory", "knowledge", "phone"] as const).map((k) => (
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
          </Panel>
          <Panel n={6} title={J.queue(queue.length)} aside={queue.length > 0 && !live(view.state) ? <button type="button" className="jv-btn sm" onClick={() => invoke("run_next").catch(err)}>{S.queue.runNext}</button> : undefined}>
            <ol className="jv-queue">{queue.length === 0 ? <li className="jv-note">{J.queueEmpty}</li> : queue.map((t, i) => (
              <li key={i}><span>{t}</span><button type="button" className="jv-icon" aria-label={S.queue.remove(t)} onClick={() => invoke("remove_queued", { index: i }).catch(err)}><X size={13} aria-hidden /></button></li>
            ))}</ol>
          </Panel>
        </div>
      </div>
    </main>
  );
}

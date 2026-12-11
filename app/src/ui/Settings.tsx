// Settings: one column of grouped rows, each a label, a one-line explanation and a control.
import { useEffect, useState, type ReactNode } from "react";
import { invoke } from "@tauri-apps/api/core";
import { CircleAlert, FolderOpen, FolderPlus, LoaderCircle, Play, RefreshCw, Volume2, X } from "lucide-react";
import { listen } from "@tauri-apps/api/event";
import { Button, IconButton, Menu, Switch } from "./primitives";
import { SPEEDS, agentItems, type Agent } from "./options";
import type { Brain } from "../model";
import { UpdateCard, fmtDate, type Update } from "./UpdateCard";
import { S } from "../strings";
import { say } from "../jarvis";

const T = S.settings;
type Conf = { speed: string; pauseOnUser: boolean; pauseIdleMs: number; agentCursor: boolean; cursorRipple: boolean; maxDim: number; theme: string; home: string; version: string; updateAuto: boolean; updateBeta: boolean; jarvis: boolean; hud: boolean; localModel: string };
type Routine = { name: string; task: string; at: string };
type Wake = { on: boolean; listening: boolean; error: string };
type Phone = { on: boolean; url?: string | null; code?: string | null };

function Row({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <div className="set-row">
      <div className="set-text"><span className="set-title">{title}</span><span className="set-hint">{hint}</span></div>
      <div className="set-ctl">{children}</div>
    </div>
  );
}

export function Settings({ agent, brain, busy, update, onAgent, onSpeed, onJarvis, onError }: {
  agent: string; brain: Brain; busy: boolean; update: Update | null; onAgent: (v: Agent) => void; onSpeed: (v: string) => void; onJarvis: (on: boolean) => void; onError: (t: string) => void;
}) {
  const [s, setS] = useState<Conf | null>(null);
  const [failed, setFailed] = useState("");
  const [voice, setVoice] = useState<"ready" | "missing" | "loading">("ready");
  const [memory, setMemory] = useState<string[]>([]);
  const [fact, setFact] = useState("");
  const [phone, setPhone] = useState<Phone>({ on: false });
  const [wake, setWake] = useState<Wake>({ on: false, listening: false, error: "" });
  const [folders, setFolders] = useState<string[]>([]);
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [draft, setDraft] = useState<Routine>({ name: "", task: "", at: "" });
  const [model, setModel] = useState("");
  useEffect(() => {
    invoke<Wake>("wake_state").then(setWake).catch(() => {});
    invoke<{ folders: string[] }>("get_knowledge").then((k) => setFolders(k.folders)).catch(() => {});
    invoke<Routine[]>("get_routines").then(setRoutines).catch(() => {});
    const uns = [listen<Wake>("wake", ({ payload }) => setWake(payload)), listen<string[]>("knowledge", ({ payload }) => setFolders(payload)),
      listen<Routine[]>("routines", ({ payload }) => setRoutines(payload))];
    return () => { uns.forEach((u) => u.then((f) => f())); };
  }, []);
  const saveRoutine = () => invoke("save_routine", { name: draft.name, task: draft.task, at: draft.at }).then(() => setDraft({ name: "", task: "", at: "" })).catch((e) => onError(String(e)));
  const addFolder = () => invoke<string | null>("pick_folder").then((f) => f && invoke("add_knowledge", { folder: f })).catch((e) => onError(String(e)));
  useEffect(() => {
    invoke<string[]>("get_memory").then(setMemory).catch(() => {});
    invoke<Phone>("phone_state").then(setPhone).catch(() => {});
    const un = listen<string[]>("memory", ({ payload }) => setMemory(payload));
    return () => { un.then((f) => f()); };
  }, []);
  const addFact = () => { const f = fact.trim(); if (!f) return; invoke("add_memory", { fact: f }).then(() => setFact("")).catch((e) => onError(String(e))); };
  useEffect(() => { invoke<"ready" | "missing">("voice_state").then(setVoice).catch(() => {}); }, []);
  const hear = () => {
    const was = voice;
    setVoice("loading");
    say(S.jarvis.sample).then(() => setVoice("ready")).catch((e) => { setVoice(was); onError(String(e)); });
  };
  const load = () => { setFailed(""); invoke<Conf>("get_settings").then(setS).catch((e) => setFailed(String(e))); };
  useEffect(load, []);
  const set = (key: keyof Conf, value: unknown) => {
    if (!s) return;
    const before = s;
    setS({ ...s, [key]: value });
    invoke("set_setting", { key, value }).catch((e) => { setS(before); onError(String(e)); });
  };
  return (
    <main className="page settings" aria-labelledby="set-h">
      <div className="page-col">
        <h1 id="set-h">{T.title}</h1>
        {failed ? (
          <div className="notice error" role="alert"><CircleAlert size={16} aria-hidden /><span>{T.loadFailed(failed)}</span><Button size="sm" onClick={load}>{S.retry}</Button></div>
        ) : !s ? (
          <div className="page-loading"><LoaderCircle size={16} className="spin" aria-hidden />{T.loading}</div>
        ) : (
          <>
            <section className="set-group" aria-labelledby="g0"><h2 id="g0">{T.groupAppearance}</h2>
              <Row title={T.theme} hint={T.themeHint}>
                <Menu label={T.theme} value={s.theme} up={false} items={(["system", "light", "dark"] as const).map((value) => ({ value, label: T.themes[value] }))} onPick={(v) => set("theme", v)} />
              </Row>

            </section>
            <section className="set-group" aria-labelledby="gj"><h2 id="gj">{T.groupJarvis}</h2>
              <Row title={T.jarvis} hint={T.jarvisHint}>
                <Switch label={T.jarvis} on={s.jarvis} onChange={(v) => { set("jarvis", v); onJarvis(v); }} />
              </Row>
              <Row title={T.talk} hint={T.talkHint}><kbd>{S.jarvis.talkKeys}</kbd></Row>
              <Row title={T.wake} hint={wake.error || (wake.on && wake.listening ? T.wakeListening : T.wakeHint)}>
                <Switch label={T.wake} on={wake.on} onChange={(v) => invoke<Wake>("set_wake", { on: v }).then(setWake).catch((e) => onError(String(e)))} />
              </Row>
              <Row title={T.hud} hint={T.hudHint}>
                <Switch label={T.hud} on={s.hud} onChange={(v) => { setS({ ...s, hud: v }); invoke("hud_show", { on: v }).catch((e) => { setS(s); onError(String(e)); }); }} />
              </Row>
              <Row title={T.voice} hint={voice === "missing" ? T.voiceDownload : voice === "loading" ? T.voiceLoading : T.voiceHint}>
                <Button size="sm" icon={voice === "loading" ? LoaderCircle : Volume2} className={voice === "loading" ? "checking" : ""}
                  disabled={!s.jarvis || voice === "loading"} onClick={hear}>{T.hearIt}</Button>
              </Row>
            </section>
            <section className="set-group" aria-labelledby="gr"><h2 id="gr">{T.groupRoutines}</h2>
              <p className="set-hint">{T.routinesHint}</p>
              <div className="mem-list">
                {routines.length === 0 ? <p className="set-hint">{T.routinesEmpty}</p> : routines.map((r) => (
                  <div className="mem-item" key={r.name}>
                    <span><b>{r.name}</b> · {r.task}{r.at && <span className="set-hint"> · {T.routineDaily(r.at)}</span>}</span>
                    <IconButton icon={Play} label={T.routineRun(r.name)} tip="none" size={14} onClick={() => invoke("queue_task", { text: r.task }).catch((e) => onError(String(e)))} />
                    <IconButton icon={X} label={T.routineDelete(r.name)} tip="none" size={14} onClick={() => invoke("delete_routine", { name: r.name }).catch((e) => onError(String(e)))} />
                  </div>
                ))}
              </div>
              <div className="routine-add">
                <input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder={T.routineName} aria-label={T.routineName} maxLength={60} />
                <input value={draft.at} onChange={(e) => setDraft({ ...draft, at: e.target.value })} type="time" aria-label={T.routineAt} title={T.routineAt} />
                <input className="wide" value={draft.task} onChange={(e) => setDraft({ ...draft, task: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") saveRoutine(); }} placeholder={T.routineTask} aria-label={T.routineTask} />
                <Button size="sm" onClick={saveRoutine} disabled={!draft.name.trim() || !draft.task.trim()}>{T.routineSave}</Button>
              </div>
            </section>
            <section className="set-group" aria-labelledby="gk"><h2 id="gk">{T.groupKnowledge}</h2>
              <p className="set-hint">{T.knowledgeHint}</p>
              <div className="mem-list">
                {folders.length === 0 ? <p className="set-hint">{T.knowledgeEmpty}</p> : folders.map((f) => (
                  <div className="mem-item" key={f}><span>{f}</span>
                    <IconButton icon={X} label={T.knowledgeRemove(f)} tip="none" size={14} onClick={() => invoke("remove_knowledge", { folder: f }).catch((e) => onError(String(e)))} /></div>
                ))}
              </div>
              <Button size="sm" icon={FolderPlus} onClick={addFolder}>{T.knowledgeAdd}</Button>
            </section>
            <section className="set-group" aria-labelledby="gm"><h2 id="gm">{T.groupMemory}</h2>
              <p className="set-hint">{T.memoryHint}</p>
              <div className="mem-list">
                {memory.length === 0 ? <p className="set-hint">{T.memoryEmpty}</p> : memory.map((f, i) => (
                  <div className="mem-item" key={i}><span>{f}</span>
                    <IconButton icon={X} label={T.memoryDelete(f)} tip="none" size={14} onClick={() => invoke("delete_memory", { index: i }).catch((e) => onError(String(e)))} /></div>
                ))}
              </div>
              <div className="mem-add">
                <input value={fact} onChange={(e) => setFact(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") addFact(); }} placeholder={T.memoryAdd} aria-label={T.memoryAdd} maxLength={300} />
                <Button size="sm" onClick={addFact} disabled={!fact.trim()}>{T.memoryAddButton}</Button>
              </div>
            </section>
            <section className="set-group" aria-labelledby="gp"><h2 id="gp">{T.groupPhone}</h2>
              <Row title={T.phone} hint={T.phoneHint}>
                <Switch label={T.phone} on={phone.on} onChange={(v) => invoke<Phone>("set_phone", { on: v }).then(setPhone).catch((e) => onError(String(e)))} />
              </Row>
              {phone.on && (
                <>
                  <div className="phone-info"><span>{T.phoneOpen}</span><b>{phone.url ?? "—"}</b><span>{T.phoneCode}</span><b>{phone.code}</b></div>
                  <p className="set-hint">{T.phoneNote}</p>
                </>
              )}
            </section>
            <section className="set-group" aria-labelledby="g1"><h2 id="g1">{T.groupAgent}</h2>
              <Row title={T.model} hint={brain.state === "ready" ? T.modelHint : brain.text}>
                <Menu label={S.controls.agent} value={agent} items={agentItems()} up={false} disabled={busy} onPick={(v) => onAgent(v as Agent)} />
              </Row>
              {agent === "local" && (
                <Row title={T.localModel} hint={T.localModelHint}>
                  <div className="mem-add"><input value={model || s.localModel} onChange={(e) => setModel(e.target.value)} aria-label={T.localModel} />
                    <Button size="sm" disabled={!model.trim() || model === s.localModel} onClick={() => { set("localModel", model.trim()); setModel(""); }}>{T.localModelSave}</Button></div>
                </Row>
              )}
              <Row title={T.speed} hint={T.speedHint}>
                <Menu label={S.controls.speed} value={s.speed} up={false} items={SPEEDS.map(([value, label, hint]) => ({ value, label, hint }))} onPick={(v) => { setS({ ...s, speed: v }); onSpeed(v); }} />
              </Row>
            </section>
            <section className="set-group" aria-labelledby="g2"><h2 id="g2">{T.groupWhileWorking}</h2>
              <Row title={T.pauseOnUser} hint={T.pauseOnUserHint}>
                <Switch label={T.pauseOnUser} on={s.pauseOnUser} onChange={(v) => set("pauseOnUser", v)} />
              </Row>
              <Row title={T.idleWait} hint={T.idleWaitHint}>
                <Menu label={T.idleWait} value={String(s.pauseIdleMs)} up={false} disabled={!s.pauseOnUser}
                  items={[1000, 2000, 3000, 5000].map((v) => ({ value: String(v), label: T.seconds(v / 1000) }))} onPick={(v) => set("pauseIdleMs", Number(v))} />
              </Row>
              <Row title={T.agentCursor} hint={T.agentCursorHint}>
                <Switch label={T.agentCursor} on={s.agentCursor} onChange={(v) => set("agentCursor", v)} />
              </Row>
              <Row title={T.ripple} hint={T.rippleHint}>
                <Switch label={T.ripple} on={s.cursorRipple} onChange={(v) => set("cursorRipple", v)} />
              </Row>
            </section>
            <section className="set-group" aria-labelledby="g3"><h2 id="g3">{T.groupScreenshots}</h2>
              <Row title={T.shotSize} hint={T.shotSizeHint}>
                <Menu label={T.shotSize} value={String(s.maxDim)} up={false} items={[1024, 1280, 1600, 1920].map((v) => ({ value: String(v), label: T.px(v) }))} onPick={(v) => set("maxDim", Number(v))} />
              </Row>
              <Row title={T.history} hint={s.home}>
                <Button size="sm" icon={FolderOpen} onClick={() => invoke("open_home").catch((e) => onError(String(e)))}>{T.openFolder}</Button>
              </Row>
            </section>
            <section className="set-group" aria-labelledby="g4"><h2 id="g4">{T.groupSafety}</h2>
              <Row title={T.hotkey} hint={T.hotkeyHint}><kbd>{S.hotkey}</kbd></Row>
              <Row title={T.approvals} hint={T.approvalsHint}><span className="set-fixed">{T.on}</span></Row>
            </section>
            <section className="set-group" aria-labelledby="g5"><h2 id="g5">{T.groupUpdates}</h2>
              {update?.latest && update.phase !== "none" && <UpdateCard u={update} busy={busy} onError={onError} />}
              <Row title={T.installedVersion} hint={update?.note || (update?.lastCheck ? T.lastChecked(fmtDate(new Date(update.lastCheck * 1000).toISOString(), true)) : T.neverChecked)}>
                <span className="set-fixed">{s.version}</span>
                <Button size="sm" icon={update?.phase === "checking" ? LoaderCircle : RefreshCw} className={update?.phase === "checking" ? "checking" : ""}
                  disabled={update?.phase === "checking"} onClick={() => invoke("update_check").catch((e) => onError(String(e)))}>{T.checkNow}</Button>
              </Row>
              <Row title={T.autoCheck} hint={T.autoCheckHint}>
                <Switch label={T.autoCheck} on={s.updateAuto} onChange={(v) => set("updateAuto", v)} />
              </Row>
              <Row title={T.beta} hint={T.betaHint}>
                <Switch label={T.beta} on={s.updateBeta} onChange={(v) => set("updateBeta", v)} />
              </Row>
            </section>
            <p className="set-version">{T.version(s.version)}</p>
            <p className="set-version">{S.trademarks}</p>
          </>
        )}
      </div>
    </main>
  );
}

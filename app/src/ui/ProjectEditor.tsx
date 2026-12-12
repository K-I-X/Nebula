// A project's name, instructions and files, in a dialog (new or edit). Every task in the project gets them.
import { useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { FileText, Paperclip, Trash2, X } from "lucide-react";
import { Button, IconButton } from "./primitives";
import { S } from "../strings";

export type Project = { id: string; name: string; instructions: string; files: string[] };
const T = S.projects;
export const fileName = (p: string) => p.split(/[\\/]/).pop() || p;

export function ProjectEditor({ p, onSaved, onDeleted, onClose, onError }: {
  p: Project; onSaved: (p: Project) => void; onDeleted: (id: string) => void; onClose: () => void; onError: (t: string) => void;
}) {
  const [d, setD] = useState<Project>(p);
  const [sure, setSure] = useState(false);
  const save = () => invoke<Project>("save_project", { project: d }).then(onSaved).catch((e) => onError(String(e)));
  const add = () => invoke<string[]>("pick_files").then((f) => f.length && setD((x) => ({ ...x, files: [...x.files, ...f.filter((n) => !x.files.includes(n))] }))).catch((e) => onError(String(e)));
  return (
    <div className="confirm-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="confirm proj-edit" role="dialog" aria-modal="true" aria-labelledby="proj-h" onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onClose(); } }}>
        <h2 id="proj-h">{p.id ? T.edit : T.create}</h2>
        <label className="proj-field"><span>{T.name}</span>
          <input autoFocus value={d.name} maxLength={60} placeholder={T.namePlaceholder} onChange={(e) => setD({ ...d, name: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter" && d.name.trim()) save(); }} /></label>
        <label className="proj-field"><span>{T.instructions}</span>
          <textarea rows={5} maxLength={4000} value={d.instructions} placeholder={T.instructionsPlaceholder} onChange={(e) => setD({ ...d, instructions: e.target.value })} /></label>
        <div className="proj-field"><span>{T.files}</span>
          {d.files.length === 0 && <p className="set-hint">{T.noFiles}</p>}
          <ul className="att-list">{d.files.map((f) => (
            <li key={f} className="att" title={f}><FileText size={13} aria-hidden /><span>{fileName(f)}</span>
              <IconButton icon={X} label={S.attach.remove(fileName(f))} tip="none" size={13} onClick={() => setD({ ...d, files: d.files.filter((x) => x !== f) })} /></li>
          ))}</ul>
          <Button size="sm" icon={Paperclip} onClick={add} disabled={d.files.length >= 10}>{T.addFiles}</Button>
        </div>
        <div className="confirm-row">
          {p.id && (sure
            ? <Button variant="danger" icon={Trash2} onClick={() => invoke("delete_project", { id: p.id }).then(() => onDeleted(p.id)).catch((e) => onError(String(e)))}>{T.deleteSure}</Button>
            : <Button icon={Trash2} onClick={() => setSure(true)}>{T.delete}</Button>)}
          <span className="grow" />
          <Button onClick={onClose}>{S.sidebar.cancel}</Button>
          <Button variant="primary" disabled={!d.name.trim()} onClick={save}>{T.save}</Button>
        </div>
      </div>
    </div>
  );
}

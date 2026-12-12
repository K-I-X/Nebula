// The one input: a large rounded box, controls in its bottom row, a round send / stop button.
import { useLayoutEffect, type ReactNode, type RefObject } from "react";
import { ArrowUp, FileText, Image, Square, X } from "lucide-react";
import { IconButton } from "./primitives";
import { S } from "../strings";

const PIC = /\.(png|jpe?g|gif|webp)$/i;
const base = (p: string) => p.split(/[\\/]/).pop() || p;

export function Composer({ value, onChange, onSubmit, onStop, inputRef, placeholder, label, disabled, canSend, running, controls, sendTitle, files, onRemoveFile, onPastePicture }: {
  value: string; onChange: (v: string) => void; onSubmit: () => void; onStop?: () => void; inputRef: RefObject<HTMLTextAreaElement | null>;
  placeholder: string; label: string; disabled?: boolean; canSend: boolean; running?: boolean; controls?: ReactNode; sendTitle?: string;
  /** Attached files (paths), shown as chips; a pasted picture comes in as a Blob. */
  files?: string[]; onRemoveFile?: (i: number) => void; onPastePicture?: (b: Blob) => void;
}) {
  // grow with the text up to about 8 lines, then scroll
  useLayoutEffect(() => {
    const t = inputRef.current;
    if (!t) return;
    t.style.height = "auto";
    t.style.height = Math.min(t.scrollHeight, 220) + "px";
  }, [value]);
  return (
    <div className={`composer ${disabled ? "off" : ""}`} onClick={(e) => { if (e.target === e.currentTarget) inputRef.current?.focus(); }}>
      {!!files?.length && (
        <ul className="att-list" aria-label={S.attach.list(files.length)}>
          {files.map((f, i) => {
            const Ic = PIC.test(f) ? Image : FileText;
            return <li key={f} className="att" title={f}><Ic size={13} aria-hidden /><span>{base(f)}</span>
              {onRemoveFile && <IconButton icon={X} label={S.attach.remove(base(f))} tip="none" size={13} onClick={() => onRemoveFile(i)} />}</li>;
          })}
        </ul>
      )}
      <textarea
        onPaste={onPastePicture && ((e) => {
          const pic = [...e.clipboardData.items].find((it) => it.kind === "file" && it.type.startsWith("image/"))?.getAsFile();
          if (pic) { e.preventDefault(); onPastePicture(pic); }
        })}
        ref={inputRef}
        value={value}
        rows={1}
        aria-label={label}
        placeholder={placeholder}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (canSend) onSubmit(); } }}
      />
      <div className="composer-bar">
        {controls}
        <span className="grow" />
        {running && onStop ? (
          <button type="button" className="send stop" onClick={onStop} aria-label={S.composer.stop} data-tip={S.composer.stopTip} data-tip-pos="top">
            <Square size={14} fill="currentColor" aria-hidden />
          </button>
        ) : (
          <button type="button" className="send" onClick={onSubmit} disabled={!canSend} aria-label={S.composer.send} data-tip={sendTitle ?? S.composer.sendTip} data-tip-pos="top">
            <ArrowUp size={18} strokeWidth={2.25} aria-hidden />
          </button>
        )}
      </div>
    </div>
  );
}

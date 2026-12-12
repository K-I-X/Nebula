// Nebula's own title bar. The main window has no Windows frame, so minimise / maximise / close can
// wear the theme (HUD buttons in Jarvis). Dragging and double-click-to-maximise come from Tauri's
// data-tauri-drag-region, and Tauri still resizes the frameless window from its edges.
import { useEffect, useState } from "react";
import { getCurrentWindow, type Window } from "@tauri-apps/api/window";
import { Copy, Minus, Square, X } from "lucide-react";
import { S } from "../strings";

const T = S.titlebar;

function win(f: (w: Window) => Promise<unknown>) {
  try { f(getCurrentWindow()).catch(() => {}); } catch { /* no window (preview) */ }
}

export function TitleBar() {
  const [max, setMax] = useState(false);
  useEffect(() => {
    let gone = false, un: (() => void) | undefined;
    try {
      const w = getCurrentWindow();
      const check = () => { w.isMaximized().then((m) => !gone && setMax(m)).catch(() => {}); };
      check();
      w.onResized(check).then((f) => (gone ? f() : (un = f))).catch(() => {});
    } catch { /* preview */ }
    return () => { gone = true; un?.(); };
  }, []);
  return (
    <header className="tb" data-tauri-drag-region>
      <div className="tb-btns">
        <button type="button" className="tb-btn" tabIndex={-1} aria-label={T.min} title={T.min} onClick={() => win((w) => w.minimize())}><Minus size={15} strokeWidth={1.6} aria-hidden /></button>
        <button type="button" className="tb-btn" tabIndex={-1} aria-label={max ? T.restore : T.max} title={max ? T.restore : T.max} onClick={() => win((w) => w.toggleMaximize())}>
          {max ? <Copy size={12} strokeWidth={1.7} aria-hidden /> : <Square size={12} strokeWidth={1.7} aria-hidden />}
        </button>
        <button type="button" className="tb-btn close" tabIndex={-1} aria-label={T.close} title={T.close} onClick={() => win((w) => w.close())}><X size={16} strokeWidth={1.6} aria-hidden /></button>
      </div>
    </header>
  );
}

// The Jarvis skin: theme "dark" (or "system" while Windows is dark) dresses the whole app in the HUD's blue.
const mq = matchMedia("(prefers-color-scheme: dark)");
let theme = (() => { try { return localStorage.getItem("nebula.theme") ?? "dark"; } catch { return "dark"; } })();

function paint() {
  const on = theme === "dark" || (theme === "system" && mq.matches);
  if (on) document.documentElement.dataset.skin = "jarvis";
  else delete document.documentElement.dataset.skin;
  window.dispatchEvent(new Event("skin"));
}
mq.addEventListener("change", paint);

paint(); // before the settings load, from the last theme seen, so the first frame is already dressed

export function applySkin(t: string) { theme = t; try { localStorage.setItem("nebula.theme", t); } catch { /* private mode */ } paint(); }

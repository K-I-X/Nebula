// Jarvis mode's voice: reads the agent's replies aloud with Windows' own speech voices (no network).
// Prefers a British male voice when one is installed, then any British voice, then any English one.
import { S } from "./strings";

const synth: SpeechSynthesis | undefined = typeof window !== "undefined" ? window.speechSynthesis : undefined;
let voice: SpeechSynthesisVoice | null = null;

export function pickVoice(voices: SpeechSynthesisVoice[]): SpeechSynthesisVoice | null {
  const gb = voices.filter((v) => /en[-_]GB/i.test(v.lang));
  return gb.find((v) => /ryan|george|thomas|oliver|alfie|elliot|male/i.test(v.name))
    ?? gb[0] ?? voices.find((v) => /^en/i.test(v.lang)) ?? voices[0] ?? null;
}

if (synth) {
  const load = () => { voice = pickVoice(synth.getVoices()); };
  load();
  synth.addEventListener?.("voiceschanged", load);
}

/** What the agent wrote, as something worth hearing: no code, tables, markdown marks or long links. */
export function plain(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " ")
    .split("\n").filter((l) => !/^\s*\|.*\|\s*$/.test(l)).join("\n")
    .replace(/https?:\/\/\S+/g, "the link")
    .replace(/[*_`#>]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 600);
}

/** Speak `text`, cutting off whatever was being said. */
export function say(text: string) {
  const t = plain(text);
  if (!synth || !t) return;
  synth.cancel();
  const u = new SpeechSynthesisUtterance(t);
  if (voice) { u.voice = voice; u.lang = voice.lang; }
  u.rate = 1.02;
  u.pitch = 0.92;
  synth.speak(u);
}

export const hush = () => synth?.cancel();

/** "Good evening, sir." for the home screen, by the hour. */
export const greeting = (hour = new Date().getHours()) =>
  hour < 5 ? S.jarvis.lateNight : hour < 12 ? S.jarvis.morning : hour < 18 ? S.jarvis.afternoon : S.jarvis.evening;

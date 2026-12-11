// Jarvis mode's voice: the app's own British voice (Piper "Alan", app/src-tauri/src/voice.rs), not
// Windows' voices. The first reply downloads it once; after that it speaks offline.
import { invoke } from "@tauri-apps/api/core";
import { S } from "./strings";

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

/** Speak `text`, cutting off whatever was being said. Resolves when playback starts. */
export function say(text: string): Promise<void> {
  const t = plain(text);
  return t ? invoke<void>("speak", { text: t }) : Promise.resolve();
}

export const hush = () => { invoke("hush").catch(() => {}); };

/** "Good evening, sir." for the home screen, by the hour. */
export const greeting = (hour = new Date().getHours()) =>
  hour < 5 ? S.jarvis.lateNight : hour < 12 ? S.jarvis.morning : hour < 18 ? S.jarvis.afternoon : S.jarvis.evening;

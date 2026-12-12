# Changelog

## 1.0.0 - Nebula

- Fix: the Jarvis voice was silent on PCs without Microsoft's Visual C++ runtime, or with an unusual character in the Windows user name. Nebula now carries the runtime for the voice engine, and if the voice still fails it says why.
- Fix: the voice engine never unpacked ("Expand-Archive: Cannot validate argument on parameter 'LiteralPath'"); Nebula now unzips it itself.
- Fix: the wake word listener could stop straight away; its script is now passed to PowerShell encoded, and if it stops it says why (for example, no microphone access).
- The microphone is now Nebula's own: **Unmute** and just talk, and each sentence becomes a command (Windows' offline recognizer, nothing recorded). **Mute** closes it. This replaces Windows voice typing (Win+H) and the separate wake word switch; Ctrl+Alt+Space now mutes and unmutes.
- The Jarvis screen is a blue holographic HUD: a strip of the month's days, a date ring, round CPU/RAM/disk gauges, drive and uptime readouts, the core framed by a degree scale, the time on its outer ring and two diagnostic wings with live CPU and memory history, and a dock of round buttons, over a hologram projector and a grid floor. It scales to fill the window (four columns on super-wide screens), and **Full screen** (F11) covers the monitor without the sidebar.
- A new look for the sidebar and the conversation: tasks as cards with a status tile (working, needs you, done, stopped, didn't finish), task count, a Jarvis card; messages with avatars, Nebula's replies in glass cards with its name, steps in their own card. The Jarvis conversation shows you and Nebula as HUD chat bubbles with the steps as a log between.
- The Jarvis screen is more hands-on: drag the core to spin it and tap it to mute or unmute, click quick commands (your routines and suggestions) under the conversation, click a panel's title to fold it, press M to mute and / to type, and clicks send a ripple across the HUD.
- The Jarvis screen shows your **battery** (a ten-segment cell that pulses while charging and turns red at 20%, charging or on battery, time left, battery saver), live **download and upload** speeds with a turning globe and history, and how many processes are running; battery and network also sit beside the core and in a new telemetry ticker along the top.
- **Timers**: say or type "set a timer for ten minutes" (or "ten minute timer for the pasta", "timer 1h 30m"), or use Modules > Timers. Running timers sit above the core; when one ends Nebula rings and says so.
- More HUD: a targeting reticle that follows the pointer, side columns that lean toward it, satellites orbiting the core, hex streams up the edges, a light sweeping across the panels, an amber edge pulse while Nebula needs your approval and a red flash when a task fails, and soft synthesized sounds (Sounds in the dock, or S).
- **Nebula does more by itself**, at once and without the agent: reminders ("remind me in 20 minutes to stretch", "remind me to call mum at 5:30 pm"), alarms ("wake me up at 6:45"), media keys ("next song", "pause the music"), volume ("volume up", "mute the sound"), a spoken **status report** ("status report", or Report in the dock) and "lock my computer". Media, volume and Lock buttons also sit under the core (scroll over them for volume).
- Jarvis screen: six **HUD colours** (Blue, Crimson, Gold, Emerald, Violet, Ice) in the dock, a **stopwatch** with laps in Modules > Timers, day / week / year progress under the clock, and a shockwave from the core whenever Nebula's mode changes.
- The sidebar on the Jarvis screen is a HUD column in the HUD's colour (cut corners, a scan line, glowing status tiles). The task list is grouped by Today, Yesterday, This week and Older, has All / Working / Done / Failed filters, and a running task shows a moving bar.
- Jarvis screen: the NEBULA wordmark decodes out of random characters as the HUD powers up and glitches now and then, panels materialise from a line of light, each panel has a signal indicator and corner brackets that stretch on hover, and the core glows in time with what Nebula is doing.
- Jarvis screen: the core tilts in 3D toward the pointer with the reactor floating in front of its frame, electric arcs crackle between the sphere and the coils (more while it works or speaks), a ring of voice bars pulses round the reactor while it listens, works or speaks, pulses of light run along the data lines into the readouts, a new boot sequence powers up a ring with a 0–100% counter, and a faint film grain sits over the HUD.
- Jarvis screen: corner brackets round the whole HUD with a session clock and a live FPS readout, giant halo rings turning behind everything and drifting colour clouds, a light running round each panel's border, a glass console under the dock, data spiralling into the core (a flood while it works), gauges that glide to each new value, Nebula's newest reply typing itself out, and the month and week at the start of the days strip.
- Text on the Jarvis screen, its sidebar and the HUD window can't be highlighted or dragged; the typing boxes still work as normal.
- **iPhone calls** (Settings > iPhone calls, with your own Twilio account): Nebula rings your real phone when a task finishes, needs your OK, fails or a timer goes off, and tells you why when you pick up; talk back to give it commands or answer "yes" / "no". Dial your Twilio number to call Nebula (your number only, after a keypad PIN). Uses a Cloudflare quick tunnel; every request must carry Twilio's signature.
- **Jarvis Dot**: a floating orb on top of every window. Click it or press Ctrl+Alt+J to call Nebula and just talk (replies are spoken, "hang up" ends the call), or type into it. Nebula calls you back: when a task finishes, needs your OK or fails, or a timer goes off while you're away, the Dot rings with Answer / Decline, and on a call you can answer approvals out loud with "yes" or "no".
- The whole app now looks like the Jarvis HUD (the new default **Jarvis** theme): an arc-reactor core and targeting grid on the home screen, a blue hex-lattice backdrop, cut-corner panels with glowing rims, angular buttons, HUD lettering, and the HUD sidebar on every screen. The old violet look is the **Space** theme in Settings > Theme.
- **Nebula Code** (sidebar, or Ctrl+Shift+K): a Claude Code-style terminal for a project folder. Ask in plain words and watch each step (files read, edits as red and green diffs, commands and their output, the to-do list); it asks before edits and commands (Yes / Always / No, keys 1 2 3), Shift+Tab switches to auto-accepting edits or plan mode, `!` runs a command yourself in the folder, and `/clear`, `/folder`, `/model`, `/help` work as you'd expect. Runs **Claude Code** or **Codex** (pick at the top right; Codex edits inside the folder in its sandbox without asking, or only reads in plan mode), and **Open in terminal** (`/terminal`) carries the conversation on in a real terminal window with the full CLI. Needs Claude Code or Codex installed and signed in.
- Fix: the microphone heard "Jarvis" as "job as", cut sentences off at the first short pause, and could stop listening until you muted and unmuted. It now knows the names Jarvis and Nebula, waits for a real pause, and restarts itself if it stops.
- Nebula draws its own title bar, so minimise, maximise and close match the theme: glowing cut-corner HUD keys in Jarvis (close glows red, and they follow the HUD colour on the Jarvis screen), rounded glass buttons in Space and Light. Drag the bar to move the window, double-click it to maximise; the edges still resize.
- Fix: Settings and the home screen wouldn't scroll (the panel look clipped them), so lower settings couldn't be reached.
- Fix: full screen on very wide screens (21:9, 32:9) squeezed the Jarvis HUD into the top of the screen; it fills the screen again.
- A new app icon: the Nebula swirl glowing inside a blue HUD ring.
- The Gemini voice now speaks through **Gemini Live** (`gemini-3.1-flash-live-preview`), the model Mark-LVIII uses, so Charon sounds like it does there; if Live fails or says something other than the line, Nebula uses Google's speech model instead.
- **Voices**: Jarvis > Voice now offers **Microsoft neural (online)**, the natural voices OpenUltron uses (Ryan or Thomas, British, or Christopher), with your own free Azure Speech key, and **Gemini (online)**, Google's Gemini speech voices read as a calm British butler (Charon by default, the voice FatihMakes's Mark-LVIII uses; also Fenrir, Puck, Kore and Aoede), with your own free Google AI Studio key. Alan (offline) stays the default, at its normal speed and without effects.
- **Personalize** (Settings): a personality (Default, Cynic, Robot, Listener, Nerd), what Nebula should know about you and how it should answer.
- **Attach files and pictures** to a task: paperclip, drag and drop, or paste a picture. Readable files go as text, pictures as images (Claude and Codex).
- **Projects**: named groups of tasks with their own instructions and files, in the sidebar.
- **Temporary chat**: a task that doesn't use or save memories and is deleted when you start another.

Nebula is Reach 0.3.0 by Carbon, renamed and extended.

- **Jarvis screen** (sidebar or Ctrl+J): a dark HUD of its own with a clock, CPU and memory meters, an arc reactor (a ring of coils, a degree scale, a turning text ring, gold arcs and a radar sweep) around a turning neural sphere (its colour follows what Nebula is doing), a boot sequence, live CPU and memory graphs, callouts on wide screens, a voice equaliser and scanlines, a drifting particle field and hex grid, side columns angled like a wraparound display that lean toward the pointer, a Speaking mode while the voice plays, and a glitch on the wordmark when the mode changes, a wide-monitor layout with the conversation beside the core, transcript, command line, and the voice, routines, memory, knowledge and phone controls. The rest of Nebula has its own space look: dark by default, a nebula glow behind every screen, a starfield and glowing core on the home screen, glass task box and violet-to-indigo controls (light theme in Settings > Theme). The sidebar and content float as glass panels over the space backdrop, with Space Grotesk headings and Manrope text, a gradient New task button, card-style Settings groups, an inset screen panel and glowing step markers.
- **Jarvis mode** (on by default, Jarvis > Voice): Unmute and talk (or type); replies and approval requests are read aloud in Nebula's own British voice (Piper "Alan", medium quality, open source, downloaded once and checked, then offline); the agent speaks like a butler. The agent can't press the talk hotkey.
- **Personal memory**: the agent saves and forgets facts about you (remember / forget tools) and every task starts with them; Jarvis > Memory to view, add and delete.
- **Background tasks**: tasks added while one runs wait in a queue (Up next) and start one after another.
- **Phone dashboard** (off by default): send tasks, reply, approve and stop from a phone on the same network, paired with a 6-digit code.
- **Routines**: named tasks, run by button, by name (typed or said) or every day at a set time.
- **Knowledge**: search_knowledge and read_knowledge tools over folders you choose (text, Word, PDF).
- **Local agent**: Codex's --oss mode on a model in Ollama on your PC; free, no account.
- **HUD window**: a small always-on-top status window with a task box and a mute button.
- New name and logo (a spiral galaxy), its own data folder (`%LOCALAPPDATA%\Nebula`, `~/.nebula`) and app id, so it can sit next to Reach.
- Updates come from K-I-X/Nebula's releases.
- The CLI is now `nebula.exe`.

## 0.3.0 (public beta)

The first release of the Reach desktop app. Earlier versions (0.1.0 to 0.2.1) were the command-line server only.

### New

- **Desktop app** (Windows 10 and 11). You type a task, and Claude Code or Codex works in your Windows apps through Reach. You need a Claude or ChatGPT account, signed in through that app's own CLI. Reach never sees your password or key.
- **Steps you can follow.** Every action is a line in a timeline: the app's own icon, one sentence, and the app and screen it happened on. The screen panel beside it shows the window the agent is working in after each step, with the agent's pointer where it acted, a Live badge and a scrubber to replay, plus a thumbnail of every window it used (click to enlarge). App icons come from your installed apps through Windows, Store apps included.
- **A calmer window.** Light and dark follow Windows. Inter, large bold headings, white and light grey surfaces, and one cobalt accent for your messages, the main buttons, the Live badge and the agent's pointer. The sidebar has New task, Search, your tasks with a status line (what it's doing now, or how it ended and when), a Screens section with a small live picture of each monitor and Idle or Working (hidden when there's nothing to show), and Settings at the bottom. Works from 900 x 600 at 100, 125 and 150 % scaling.
- **Approvals.** Before anything that sends, pays, deletes or signs in, the agent stops and shows a card ("Claude is asking" or "ChatGPT is asking"): what, where, the content, whether it can be undone, and a crop of the screen with the target outlined, in a full-width card above the composer. You pick Approve, Edit or Deny on one row. No answer in 2 minutes counts as Deny. The engine also stops on buttons named like Send, Pay or Delete, even if the agent didn't ask.
- **Stop and take over.** Stop in the window, or Ctrl+Alt+Esc from anywhere. Take over pauses the agent while you use the PC, and Give back lets it carry on.
- **Its own pointer, with a tag.** A slim arrow in the accent colour shows where the agent is working, separate from your mouse. A tag on the arrow says what it's doing in a word (Typing, Clicking), or Needs your OK, Paused, Stopped, Done with a check, or what went wrong. Amber when it needs your OK, dimmed when paused or stopped, red only on errors. No timers; the step itself is in the timeline. The live view draws the same pointer and tag. When an approval is waiting, the tag grows into a small card with Approve, Edit and Deny. It stays still when Windows' "Animation effects" is off, never takes the focus from the app you're in, and never appears at your own mouse pointer, only where the agent is working. Reach pauses while you use the mouse or keyboard: before clicks and keys, and also before it presses a button or fills a field for you.
- **New logo.** A pointing hand, the index finger reaching toward a dot, traced from a drawn concept into smooth curves, with no background tile. Hand and dot are one colour that follows the surface: near-black on light, white on dark. In the app it follows the Theme setting; the tray and taskbar icons follow Windows' taskbar theme and switch when it changes. At 16 and 24 px the curled fingers close into one shape, and 16 px drops the dot. The exe, installer and shortcut icon, which can't switch, is white with a thin dark outline so it reads on both.
- **Service names.** ChatGPT and Claude are shown by name only, with a small status dot; no service logos (see `docs/branding.md`).
- **Update check.** When a newer version is published on GitHub, a card in the window shows the installed and latest versions, what's new (as plain text), and Install, Remind me later and Skip this version. Install downloads the installer only from this project's GitHub release and checks it against the release's `SHA256SUMS.txt` (and its signature, once releases are signed). Then it asks once before closing Reach to install. It never shows over a running task or installs during one. The check sends no identifiers, and you can turn it off in Settings (see `docs/privacy.md`).
- **Task menu.** Right-click a task in the sidebar, or use its "..." button: Rename, Open run folder, Copy task text, Stop (while it runs) and Delete (after a confirm; removes its log and screenshots). F2 renames and Delete deletes.
- **Switch model or speed mid-task.** The pickers stay in the reply box and apply to your next message; a line in the thread says when you switched model.
- **Approvals keep your place.** After you press Approve or Edit, the app the agent was working in gets the focus back, so its next key goes to the right window.
- **Opens apps by name.** For example, "work something out in Calculator" starts Calculator itself.
- **Warns about text on screen aimed at the AI.** If a window contains text that tries to give the agent instructions, Reach shows a warning, and the agent is told not to follow it.
- **Settings:** speed (Instant, Fast, Human), pause while you use the PC, the agent's cursor, Theme (System, Light, Dark; Reach only, your Windows setting stays the same), and Updates (check automatically, include beta versions, Check now). Settings and About show the installed version.
- **Installer** for your user account only, no admin needed. A portable exe and the command-line server are built too.
- The MCP server for other agents keeps port 7420, the same token and the same tool names.

### Tested

On one Windows 11 PC, with Claude Code as the agent, in test windows Reach opens itself (a fake mail app, a text editor, an order-status window):

- A full task in Notepad, and one where the agent opened Calculator by name and used it.
- Approve, Edit and Deny on a mail that would be sent. Nothing real was sent.
- Stop in the window (under 1 second) and the Ctrl+Alt+Esc hotkey.
- Take over and Give back.
- A password field: the agent stops and asks you to type it.
- Light and dark themes, in the real window and in the design preview.
- A test mode (`REACH_TEST_SCREEN`) that keeps the agent inside the test window: no opening apps, no actions or clicks in other windows, screenshots fenced to the test window.
- 125 % and 150 % display scaling on two monitors, at the minimum size (900 x 560) and a large size.
- The redesigned window with five sample tasks at 900, 1200 and 1600 px wide in light and dark, and at 125 % and 150 % scaling (`docs/gallery/5-real-window/`).
- The installer: silent install, the installed app starting, and silent uninstall. Your run history and settings are kept.
- ChatGPT (Codex) with a stand-in CLI: a task, a question, a reply that resumes the run, the signed-out message, and Stop.
- The pointer and tag: every state and the approval card, light and dark, at 100, 125 and 150 % on a real display, over white, black, a photo and busy app windows; and two real runs in the Test Pad, one dark and one light, from the task to Done: the live view, the window thumbnails, the approval card, Approve and the Save box (`docs/gallery/2-real-run/`, and the README screenshots: VS Code, prices.py).
- The update check against a local fake GitHub: no update, update available, skipped, remind me later, beta versions on and off, drafts ignored, a wrong checksum (refused, file deleted), a cancelled download, a server error, rate limiting, offline, and Install refused during a task.
- A real update on a test PC: the installed 0.3.0 found a dummy 0.3.1 on the local fake GitHub, downloaded and checked it, closed, ran the installer, and came back as 0.3.1 with its settings. Then it was uninstalled and everything it touched was put back.

### Not tested yet

- **ChatGPT end to end.** Tested with a stand-in CLI and with real Codex up to sign-in, but no full task has run with a signed-in ChatGPT account.
- **The admin-window check.** Windows blocks input into apps running as administrator. Reach checks for this and says so, but the check hasn't been tried against a real elevated window.
- **Unsigned build.** The installer and exes aren't code-signed yet, so Windows SmartScreen warns before the first start. Check downloads against `SHA256SUMS.txt`. Signing is planned through SignPath Foundation (see `docs/signing.md`).
- **The update check against a real GitHub release.** The whole update has run on a test PC, but against a local copy of GitHub's API. 0.3.0 is the first release the check can find newer versions from.
- **Reporting hidden instructions.** The app's own warning works. The agent's prompt now asks it to quote such text in its reply, but that wording hasn't been run against the real model yet.
- The installer on a clean PC, and languages other than English (the words that make Reach stop and ask are English only).

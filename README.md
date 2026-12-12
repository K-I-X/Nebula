<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/png/nebula-dark-128.png">
    <img src="assets/brand/png/nebula-light-128.png" alt="" width="64">
  </picture>
</p>

# Nebula

**Your Windows PC, run by voice.** Tell Nebula what you want done, out loud or typed, and Claude or ChatGPT does it in your real apps while you watch every step. Anything risky waits for your OK.

<p align="center"><img src="docs/images/jarvis-hud.png" alt="The Jarvis screen: a blue holographic HUD with the date, CPU, RAM and disk gauges, a battery cell and network globe, a glowing core with two running timers above it, the conversation, modules and a dock of round buttons" width="100%"></p>

<p align="center"><b>Talk to it</b> · <b>it talks back</b> · <b>it uses your apps</b> · <b>it asks before anything risky</b> · <b>no API keys</b></p>

| | |
|---|---|
| 🎙️ **Hands-free** | Unmute and just talk. Every sentence is a command; "stop" stops. Offline speech recognition, nothing recorded. |
| 🗣️ **A voice of its own** | Replies in **Alan**, a British Piper voice that runs on your PC. |
| 🖥️ **Jarvis HUD** | A full-screen holographic dashboard: live CPU, RAM, disk, **battery**, **network**, timers, the agent's work, scaling up to 5120 × 1440. |
| 🧠 **Remembers you** | "Remember that my sister is called Mia" sticks for every later task. |
| ⏱️ **Timers, reminders, alarms** | "Remind me in 20 minutes to stretch", "wake me up at 6:45": Nebula rings and tells you. Plus a stopwatch. |
| 🎵 **Media and PC control** | "Next song", "volume up", "lock my computer", or the buttons under the core. Works with any player. |
| 📊 **Status report** | "Status report": the time, CPU, memory, battery, timers and queue, read out loud. |
| 🎨 **Six HUD colours** | Blue, Crimson, Gold, Emerald, Violet or Ice, one click in the dock. |
| 📱 **Phone remote** | Send tasks, approve and stop from your phone on the same Wi-Fi. |
| 🔒 **Safe by default** | Approval cards before sending, paying, deleting or signing in, plus an engine check that catches what the model forgets. |

Nebula is based on [Reach](https://github.com/carbongotfound/reach) by Carbon (MIT License). The screenshots further down are from Reach and still show its name and logo; the HUD above is Nebula's own preview with sample data.

**Public beta, version 1.0.0.** It works for the tasks in [CHANGELOG.md](CHANGELOG.md), but expect rough edges. See [Known issues](#known-issues) for what hasn't been tested yet.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/screen-approval-dark.png">
  <img src="docs/images/screen-approval-light.png" alt="Nebula after writing a function in prices.py in VS Code, asking before it saves, with Approve, Edit and Deny">
</picture>

*A real run with Claude, sped up: "In VS Code, write a function in prices.py that adds up a list of prices, then save it. Ask me before you save." The light run took 19 steps and about 43 seconds (shown at 1.8x); the dark run took 17 steps and about 37 seconds (shown at 1.5x). Both include the approval card and the Approve press. The agent worked in a throwaway folder, with Nebula's test mode limiting it to the VS Code window. On the right, the screen panel shows the window after each step and a thumbnail of each window it used.*

## What it does

You type a task. The agent (Claude Code or Codex, signed in with your own account) works in your Windows apps through Nebula. It reads their controls with UI Automation and falls back to the mouse and keyboard. Each step shows up in a timeline, with a picture of the window after it.

<table>
  <tr>
    <td width="50%">
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/screen-start-dark.png"><img src="docs/images/screen-start-light.png" alt="The start screen with the task box, the agent picker and past tasks"></picture>
      <br><b>Start.</b> Type a task, pick Claude or ChatGPT and a Speed. Past tasks stay in the sidebar.
    </td>
    <td width="50%">
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/screen-working-dark.png"><img src="docs/images/screen-working-light.png" alt="A running task: the steps as a timeline, the screen with the agent's pointer, and the window it works in"></picture>
      <br><b>Working.</b> Every step, in which app and on which screen. The screen panel shows the window after each step, with a thumbnail of each window used.
    </td>
  </tr>
  <tr>
    <td>
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/screen-approval-dark.png"><img src="docs/images/screen-approval-light.png" alt="An approval card asking before a file is saved"></picture>
      <br><b>Approval.</b> Before it sends, posts, pays, deletes or signs in, you get a card: what, where, the exact content, why, and whether it can be undone. Approve, Edit or Deny.
    </td>
    <td>
      <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/screen-done-dark.png"><img src="docs/images/screen-done-light.png" alt="A finished task with the agent's summary"></picture>
      <br><b>Done.</b> The agent says what it did and how it checked. Reply to continue, or replay the steps.
    </td>
  </tr>
</table>

Nebula opens in its **Jarvis** theme: every screen is dressed like the Jarvis HUD. The home screen has an arc-reactor core over a targeting grid, a deep blue backdrop with a hex lattice, cut-corner panels with glowing rims, angular buttons, and Orbitron and Rajdhani lettering; tasks, messages, approvals and Settings all follow. Settings > Theme also has **Space** (the earlier violet starfield look), **Light**, and **System** (Jarvis when Windows is dark, Light otherwise).

While it works, the agent's own pointer moves on your screen, separate from your mouse, with a small tag on its tail that says what it's doing. When it needs your OK, the tag opens into Approve, Edit and Deny.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/pill-dark-page.png"><img src="docs/images/pill-light-page.png" alt="The tag on the agent's pointer: the agent's name while it works, Needs your OK, Paused while you work, Done, and an error"></picture>

When a new version is published on GitHub, Nebula shows a card with Install, Remind me later and Skip this version. It installs only when you press Install, and only after checking the download against the release's checksums.

## Jarvis mode

Jarvis has its own screen: **Jarvis** at the bottom of the sidebar, or **Ctrl+J**. It's on by default; switch it off with Jarvis > Modules > Voice > Jarvis mode.

### Talk to it

- **Unmute and talk.** Press **Unmute** (on the Jarvis screen, its dock, next to the task box, in the HUD window, **M** on the Jarvis screen, or **Ctrl+Alt+Space** from anywhere). Each sentence Nebula hears becomes a command, as if you'd typed it. "Hey Nebula" or "Hey Jarvis" in front is optional (Nebula knows both names), it waits for a real pause before it takes the sentence, and if the microphone trips over the audio device it starts again by itself; "stop" stops the task. **Mute** when you're talking to someone else. It starts muted.
- **It listens on your PC.** Nebula uses Windows' own offline speech recognizer (System.Speech). It doesn't record or send audio, and it ignores what it hears while it's speaking, so it doesn't answer itself.
- **It talks back.** When a task finishes or needs your reply, Nebula reads the answer aloud in **Alan**, a British voice from [Piper](https://github.com/rhasspy/piper) (open source, runs on your PC). When it needs your approval, it says what for. It calls you "sir" and keeps it short.

### The voice

Pick it in Jarvis > Voice > **Voice**:

- **Alan (offline)**, the default: Piper's British voice, run on your PC. Free and private, but it sounds synthetic.
- **Microsoft neural (online)**: Microsoft's natural voices, the ones [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) uses: **Ryan** (British, the default), Thomas (British) or Christopher (American, slowed and deepened like OpenUltron's). It needs your own Azure Speech key: at [portal.azure.com](https://portal.azure.com) create a **Speech** resource on the Free (F0) tier (500,000 characters a month), then copy **KEY 1** and its **Location/Region** (for example `uksouth`) from Keys and Endpoint into Jarvis > Voice and press Save. Every sentence Nebula says is sent to Microsoft to be spoken.
- **Gemini (online)**: Google's Gemini voices, read as a calm British butler, spoken by the same **Gemini Live** model Mark-LVIII uses (`gemini-3.1-flash-live-preview`), with Google's speech model as a backup if Live fails or strays from the line. **Charon** (the default) is the deep, composed voice many Jarvis-style projects use; Fenrir, Puck, Kore and Aoede are there too. It needs your own free API key from [Google AI Studio](https://aistudio.google.com) (Get API key): paste it under the voice and press Save. Every sentence Nebula says is sent to Google to be spoken, so it needs the internet, and Google's free-tier limits apply. If Gemini fails, Nebula says why.

Nebula doesn't copy any actor's voice.

### The Jarvis Dot

A glowing orb that floats on top of every window (bottom right; drag it anywhere). Click it to open a small card with a task box, or **call** Nebula: press the green phone button or **Ctrl+Alt+J** from anywhere. On a call the microphone is open and every reply is spoken, the orb ripples while it listens and pulses while it talks, and a call timer runs. Say "hang up" (or press End call) to finish.

Nebula calls you too. When a task finishes, needs your OK or fails, or a timer, reminder or alarm goes off while you're away from Nebula's window, the Dot rings with Answer and Decline. Answer and Nebula tells you, for example reading the reply or asking "Say yes or no" for an approval, then keeps listening. An unanswered call becomes a missed call (a red badge) after 30 seconds. Switch the Dot or its calls off in Jarvis > Voice.

### iPhone calls

Nebula can ring your real phone, and you can ring it, through your own [Twilio](https://www.twilio.com) account (Twilio charges for the number and the minutes; a free trial can call your own verified number, after a short trial message).

1. In Twilio, get a phone number with voice. Your Account SID and auth token are on the Console home page.
2. In Nebula, open Settings > iPhone calls. Fill in the SID, token, Twilio number, your phone number and a 4–8 digit PIN, then switch on **Call my phone**. Nebula downloads Cloudflare's tunnel once and connects; the row says "Connected" when your phone can ring. Press **Test call** to hear it.
3. Now, where the Jarvis Dot would ring, your phone rings instead. Pick up and Nebula tells you why it called (a finished task, an approval to answer with "yes" or "no", a failure or a timer), then listens: talk to it like the microphone, and say "hang up" when you're done.
4. To call Nebula, dial your Twilio number from your phone, type the PIN and talk.

Calls work only while the PC is on with Nebula running. Nebula points your Twilio number's incoming calls at itself each time it connects, replacing what was set there. Your speech is turned into text by Twilio, and Nebula's answers are read by Twilio's British voice. [docs/privacy.md](docs/privacy.md) has the details.

### Nebula Code

A coding terminal in the sidebar (**Nebula Code**, or **Ctrl+Shift+K**), in the style of Claude Code. Pick a project folder, then ask in plain words: "fix the rounding bug", "add a test for this", "explain how login works". The agent reads and searches your files, edits them and runs commands, and the window shows each step as it happens: `● Read(src/app.ts)` with its result under it, red and green lines for every edit, its to-do list, and what it's doing next.

- **Permissions.** By default it asks before every edit or command: **1** Yes, **2** Yes and don't ask again (for that command or tool, until you clear), **3** No. **Shift+Tab** switches to auto-accepting edits, or plan mode (it only plans and changes nothing).
- **Terminal.** Start a line with `!` to run it yourself in the folder (PowerShell): the output shows in the window, and the agent sees it with your next message.
- **Claude or Codex.** Pick the agent at the top right (or `/model codex`). Claude asks as above. Codex can't stop to ask from inside Nebula, so it works in its own sandbox instead: it edits files and runs commands inside the project folder without asking, or, in plan mode (Shift+Tab), only reads.
- **Open in terminal** (the terminal button, or `/terminal`) opens a real terminal window in the folder with the full Claude Code or Codex terminal app, carrying on the same conversation.
- **Commands:** `/clear` (start over), `/folder` (pick another folder), `/model`, `/mode`, `/plan`, `/terminal`, `/help`. **Esc** stops, the arrow keys bring back earlier messages.

Nebula Code runs [Claude Code](https://claude.com/claude-code) or OpenAI's [Codex CLI](https://github.com/openai/codex), which has to be installed and signed in on the PC (run `claude`, or `codex login`, once). It uses your own Claude or ChatGPT plan, not Nebula's agent setting. The conversation lasts until you clear it or close Nebula.

### The HUD

| Panel | What it shows |
|---|---|
| **Time** | A date ring with a ticking second hand, the clock, the date, and how far through the day, week and year you are; the month's days run along the top. |
| **System** | Round CPU, RAM and disk gauges, memory and drive bars, uptime. |
| **Power** | Your **battery** as a ten-segment cell (pulses while charging, turns red at 20%), charging or on battery, time left, battery saver; on a desktop, "Mains power". Below it a turning globe with live **download and upload** speeds and their history. |
| **Core** | The arc reactor and neural sphere, coloured by what Nebula is doing (standing by, listening, working, speaking, needs you, failed), with CPU and memory history wings, CPU / RAM / battery / network readouts, orbiting satellites and a hologram projector. A shockwave rings out whenever the mode changes. Underneath: media keys (previous, play/pause, next), volume down/mute/up (or scroll over them) and Lock. |
| **Conversation** | You and Nebula as HUD chat bubbles, the agent's steps as a log, quick-command chips (your routines and suggestions) and a command bar. |
| **Agent link** | Online or not, the agent (Claude, ChatGPT or Local), the voice, the microphone, how many processes are running. |
| **Modules** | Tabs for routines, **timers** (and a stopwatch with laps), memory, knowledge folders, the phone dashboard and voice settings. |
| **Up next** | Tasks waiting their turn. |

A telemetry ticker scrolls along the top (hover to pause it), and a dock of round buttons runs along the bottom: Mute, Stop, Run next, Hear it, HUD window, Full screen, **Report**, Sounds, Tasks, Settings, and the **HUD colour** swatches (Blue, Crimson, Gold, Emerald, Violet, Ice; warnings stay red and amber in every colour).

**It's alive.** The core tilts in 3D toward your pointer, electric arcs crackle round the sphere, a ring of voice bars pulses while it listens or speaks, and light runs along the data lines. Text on the HUD can't be highlighted, so it stays a display, not a page (the typing boxes work as normal).

**It's hands-on.** Drag the core to spin it; tap it to mute or unmute. Click a panel's title to fold it. A targeting reticle follows your pointer, the side columns lean toward it, and clicks send a ripple across the glass. Soft synthesized sounds mark button presses, mode changes and the mic opening (**S** or the Sounds button turns them off). The whole edge pulses amber when Nebula needs your approval and flashes red when a task fails.

**The sidebar joins in.** On the Jarvis screen the task list turns into a HUD column in the same colour as the HUD: cut corners, a scan line, glowing status tiles. Everywhere, tasks are grouped by Today, Yesterday, This week and Older, with filters for All, Working, Done and Failed, and a running task shows a moving bar.

**Any screen size.** The HUD scales to fill the window, from a laptop to a 5120 × 1440 super-wide (which gets four columns). **Full screen** (dock button or **F11**; **Esc** leaves) hides the sidebar and covers the monitor.

**Things Nebula does itself.** These happen at once, on your PC, without Claude or ChatGPT. Say them with the mic unmuted, or type them in the command bar:

| Say or type | What happens |
|---|---|
| "Set a timer for 5 minutes", "ten minute timer for the pasta", "timer 1h 30m" | A timer above the core; it rings and Nebula says so when it ends. Modules > Timers has one-click 1 to 60 minutes and a stopwatch. |
| "Remind me in 20 minutes to stretch", "remind me to call mum at 5:30 pm" | A reminder: "Sir, a reminder: call mum." |
| "Set an alarm for 7 am", "wake me up at 6:45" | An alarm at that time (tomorrow if it's already past). |
| "Play", "pause the music", "next song", "previous track" | The media keys, for whichever player is playing. |
| "Volume up", "turn it down", "mute the sound" | System volume, 10% a step. |
| "Status report", "how's my battery?" | Nebula reads out the time, CPU, memory, battery, timers and queue. |
| "Lock my computer" | Locks Windows, like Windows+L. |

Timers, reminders and alarms last until you close Nebula. Anything else you say goes to the agent as a task.

| Key | On the Jarvis screen |
|---|---|
| **M** | Mute / unmute |
| **/** | Jump to the command bar (**Esc** leaves it) |
| **S** | Sounds on / off |
| **F11** / **Esc** | Full screen / leave it |
| **Ctrl+Alt+Space** | Mute / unmute, from anywhere |
| **Ctrl+Alt+J** | Call Nebula through the Jarvis Dot (answers a ringing call, or hangs up), from anywhere |
| **Ctrl+Shift+K** | Open Nebula Code |
| **Ctrl+Alt+Esc** | Stop the task, from anywhere |

### The voice download

The voice downloads once, the first time Nebula speaks: about 85 MB, the Piper engine from its GitHub release and the voice from Piper's Hugging Face page, each checked against a fixed SHA-256 before it's used. It goes into `%LOCALAPPDATA%\Nebula\voice`, and after that Nebula speaks offline. Piper needs Microsoft's Visual C++ runtime, so Nebula carries those three files (msvcp140, vcruntime140, vcruntime140_1) and puts them next to the engine; you don't have to install anything. **Hear it** in the dock plays a sample.

## Make it yours

- **Personalize** (Settings > Personalize): pick a **personality** (Default, Cynic, Robot, Listener or Nerd), tell Nebula about yourself ("I'm a teacher in Leeds, I use Outlook") and how it should answer ("keep it short, call me Sam"). Every task starts with these. They never override the safety rules or approvals.
- **Attach files and pictures**: the paperclip next to the task box, drag files onto the window, or paste a picture (Ctrl+V). Up to 10 files. Text, Word, PDF and other readable files go to the agent as text (up to 40,000 characters each); pictures (PNG, JPEG, GIF, WebP, up to 5 MB) go as images. Pasted pictures are saved in `attachments` in Nebula's folder.
- **Projects**: the folder button next to Projects in the sidebar. A project has a name, instructions ("Budget is 1,200 euros, prefer trains") and up to 10 files. Open a project and every task you start in it gets its instructions and files, and the sidebar shows only its tasks. The bar above the task box shows which project you're in; × leaves it.
- **Temporary chat**: the dashed bubble next to the task box. That task doesn't read or save memories, and it leaves your task list (its folder is deleted) when you start another task or restart Nebula.

## Memory, background tasks, phone and HUD

- **Memory.** Say "remember that my sister is called Mia" in any task, and Nebula keeps it and uses it in every later task. "Forget Mia" removes it. Jarvis > Memory lists everything it knows about you, where you can add and delete facts. Nothing in memory leaves your PC except as part of a task's instructions to Claude or ChatGPT.
- **Background tasks.** Type a new task while one is running and it waits under the task box in **Up next**. When a task ends, the next one starts by itself. Stop holds the queue until you press **Run next**.
- **Phone dashboard.** Jarvis > Phone > switch it on, then on your phone (same Wi-Fi) open the address it shows and enter the 6-digit code. From the phone you can send tasks, reply, approve or deny, and stop. It only answers devices on your local network, the code changes every time you switch it on, and 5 wrong codes lock it for a minute. It's plain HTTP, so use it on your home Wi-Fi, not public Wi-Fi.
- **HUD window.** A small always-on-top window at the top right with Nebula's status, the step it's on or its last reply, Approve and Deny when it needs you, and its own task box and mute button. Close it with its X (Jarvis > HUD window brings it back).

- **Routines.** Jarvis > Routines: save a task under a name (for example "Morning briefing"), optionally at a daily time. Run it from its button on the home screen, or type or say its name, from the window, the HUD or your phone.
- **Knowledge.** Jarvis > Knowledge > Add folder: the agent can search your notes, Word files, PDFs and text files in those folders, and read the ones it needs. It can't read anything outside them.
- **Local (free).** A third agent next to Claude and ChatGPT: a free model running on your PC with [Ollama](https://ollama.com), so no account at all. Install the Codex CLI (`npm install -g @openai/codex`) and Ollama, run `ollama pull gpt-oss:20b` (or pick another model in Settings), then choose **Local** in the agent menu. It's slower and less reliable at using apps than Claude or ChatGPT, and needs a strong PC.

These features were inspired by FatihMakes's [Mark-LVIII](https://github.com/FatihMakes/Mark-LVIII) and [OpenUltron](https://github.com/codeWithNitish01/OpenUltron); the code is Nebula's own.

## Install

Download from the [Releases](https://github.com/K-I-X/Nebula/releases) page:

- `Nebula_<version>_x64-setup.exe`: the installer (per user, no admin needed). It installs to `%LOCALAPPDATA%\Nebula` and adds Start menu and Desktop shortcuts. Uninstalling (Settings > Apps) removes the app but keeps your run history and settings in that folder; delete the folder to remove them too.
- `Nebula-<version>-portable.exe`: a single exe you can run from anywhere.
- `SHA256SUMS.txt`: check a download with `Get-FileHash <file>` in PowerShell.

Tested on Windows 11. Windows 10 with the WebView2 runtime should work but hasn't been tested.

**SmartScreen.** The builds are not code-signed yet, so Windows shows "Windows protected your PC" the first time. Choose **More info**, then **Run anyway**. [docs/signing.md](docs/signing.md) explains why and the plan for signing.

## Sign in with Claude or ChatGPT, or run Local

Nebula has no API keys and no account of its own. It runs an agent CLI that you have already signed in to:

| Agent | Install | Sign in |
|---|---|---|
| Claude | Claude Code (`claude`) | Run `claude` in a terminal once and sign in with your Claude account. |
| ChatGPT | Codex CLI (`codex`) | Run `codex login` and sign in with your ChatGPT account. |

Pick the agent in the task box's footer. If the CLI isn't installed or isn't signed in, Nebula says so and offers Retry. Your usage counts against that account's plan.

## Speed

The Speed setting in the footer controls how the mouse and keyboard move when the agent has to use them:

- **Instant**: no visible motion; the pointer jumps and text is typed in bulk.
- **Fast** (the app's default): quick, short moves.
- **Human**: curved mouse paths and natural typing, about 39 ms per key.

It changes less than you might expect. Nebula prefers UI Automation (pressing a button or filling a field through its control), which doesn't move the mouse at all. In the timing tests the demo task took 26 to 30 seconds at every Speed; almost all of that was the model thinking between steps.

## Safety

- **The agent asks first.** The system prompt tells it to call an approval tool before it sends, posts, submits, pays, deletes, installs, signs in or shares. You see an approval card. No answer in 2 minutes counts as Deny.
- **Nebula checks anyway.** Right before a press on a control whose name says send, submit, pay, delete, sign in and so on, the engine stops and asks, even if the agent forgot. This check runs in Nebula, not in the model.
- **Stop at any time** with the Stop button or **Ctrl+Alt+Esc** from anywhere. It halts the action in progress and ends the agent.
- **It waits for you.** If you move the mouse or type, Nebula pauses before its next action (a click, a key, or pressing a button or filling a field for you) until you've been idle for 2 seconds. Only looking at the screen goes on meanwhile. **Take over** holds it until you press Give back.
- **Screen text is data.** The prompt tells the agent not to follow instructions it reads on screen, and Nebula warns when tool output contains phrases aimed at the agent.
- **Everything is logged.** Every run is saved with its steps, messages, approvals and screenshots, and can be replayed.

The engine check has gaps: keyboard shortcuts, unnamed or icon-only buttons, custom-drawn apps and non-English labels are not caught. [docs/safety.md](docs/safety.md) has the full table and the tests behind each claim.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/how-it-works-dark.svg">
  <img src="docs/images/how-it-works-light.svg" alt="You talk to the Nebula app. The app runs the agent CLI, which talks to Anthropic or OpenAI. The agent calls Nebula's tools over a local MCP server; the Nebula engine checks each action and drives your Windows apps.">
</picture>

- The **app** (Tauri 2 and React) starts the agent CLI for each task and gives it Nebula's tools through an MCP server on `127.0.0.1`, protected by a random token.
- The **engine** (`crates/reach-core`, Rust) carries out each tool call: list and focus windows, read and press controls with UI Automation, take screenshots, and move the mouse and type when there is no other way.
- `crates/reach` is the same engine as a command-line tool with a tray icon. The older C# version (0.2.x) is in the history under the `v0.2.1` tag.

## What leaves your PC

Nebula itself sends nothing about you: no telemetry, no account. The app checks GitHub for a newer release after it starts and every 6 hours. That request carries no identifiers, and you can turn it off in Settings. The agent CLI sends your task, its prompt, the screenshots it takes and the text it reads from apps to Anthropic or OpenAI to be answered. Run logs, settings and screenshots stay on your PC. [docs/privacy.md](docs/privacy.md) lists exactly what goes where.

## Known issues

- Windows only. Windows blocks input into apps running as administrator; Nebula checks for this and says so, but that check hasn't been tested yet.
- Each step waits for the model, so a simple task takes tens of seconds. Nebula is for tasks you'd rather not do by hand, not for speed.
- The agent works on your real desktop, with your mouse. Use the PC lightly or let it pause for you.
- **ChatGPT (Codex): not tested end to end.** It's tested with a stand-in CLI and with real Codex up to sign-in, but no full task has run with a signed-in ChatGPT account. The app marks it "Not tested yet" in the agent picker.
- **English only.** The words that make Nebula stop and ask (Send, Pay, Delete, Sign in and so on) are English. Buttons in other languages aren't caught by the engine guard; the agent's own approval request still applies.
- The update check and a full update (0.3.0 to a test 0.3.1) have run against a local copy of GitHub's API, not yet against a real release.
- The builds are unsigned (see above). The installer has been tested (install, start, silent uninstall) on one PC, not yet on a clean one.

## Build from source

Needs Windows, Rust (stable) and Node.js 22.

```powershell
cd app
npm ci
npm run build
cd ..
cargo build --release -p reach-app -p reach
```

That gives `target\release\reach-app.exe` (the app) and `target\release\reach.exe` (the command-line engine). For the installer, run `npx tauri build --bundles nsis` in `app`. Tests: `cargo test -p reach-core -p reach-app`. The same steps run for every pushed `v*` tag in [.github/workflows/build.yml](.github/workflows/build.yml), which makes a draft release.

## Contributing

Issues and pull requests are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first; UI changes follow [docs/design.md](docs/design.md). Report security problems privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). Nebula is a modified copy of [Reach](https://github.com/carbongotfound/reach), Copyright (c) 2026 Carbon, used under the MIT License; the LICENSE file keeps Carbon's notice as that license requires.

Claude is a trademark of Anthropic. ChatGPT and OpenAI are trademarks of OpenAI. Nebula is not affiliated with or endorsed by either.

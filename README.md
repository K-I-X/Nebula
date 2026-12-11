<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/png/nebula-dark-128.png">
    <img src="assets/brand/png/nebula-light-128.png" alt="" width="64">
  </picture>
</p>

# Nebula

Nebula lets Claude or ChatGPT use the apps on your Windows PC for you, and with **Jarvis mode** you can talk to it and it talks back. You watch every step and approve anything risky before it happens.

Nebula is based on [Reach](https://github.com/carbongotfound/reach) by Carbon (MIT License). The screenshots below are from Reach and still show its name and logo.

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

Nebula opens in its dark space theme: a nebula glow behind every screen, a starfield and glowing core on the home screen, a glassy task box, and the sidebar and content floating as glass panels. Settings > Theme switches to light, or to follow your Windows setting.

While it works, the agent's own pointer moves on your screen, separate from your mouse, with a small tag on its tail that says what it's doing. When it needs your OK, the tag opens into Approve, Edit and Deny.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/pill-dark-page.png"><img src="docs/images/pill-light-page.png" alt="The tag on the agent's pointer: the agent's name while it works, Needs your OK, Paused while you work, Done, and an error"></picture>

When a new version is published on GitHub, Nebula shows a card with Install, Remind me later and Skip this version. It installs only when you press Install, and only after checking the download against the release's checksums.

## Jarvis mode

Jarvis has its own screen: **Jarvis** at the bottom of the sidebar, or Ctrl+J. It's a dark HUD, separate from the plain Nebula screens: a clock, CPU and memory meters, the agent picker, the voice switches, an animated core that shows whether it's listening, working or needs you, a live transcript, a command line, and tabs for routines, memory, knowledge and the phone dashboard. Tasks you start there stay on the Jarvis screen. Jarvis mode is on by default; switch it off with Jarvis > Voice > Jarvis mode.

The Jarvis screen scales to fill any window, from a laptop to a 5120 x 1440 super-wide (which gets five columns). **Full screen** (its dock button, or F11; Esc leaves) hides the sidebar and covers the whole monitor. Along the bottom is a dock of round buttons: Mute/Unmute, Stop, Run next, Hear it, HUD window, Full screen, Tasks and Settings.

- **Talk to it.** Press **Unmute** (on the Jarvis screen, next to the task box, in the HUD, or **Ctrl+Alt+Space** from anywhere) and just talk: each sentence Nebula hears becomes a command, as if you'd typed it ("Hey Nebula" in front is optional, "stop" stops the task). It listens with Windows' own offline speech recognizer; nothing is recorded or sent. **Mute** closes the microphone; mute when you're talking to someone else. It's muted until you unmute it.
- **It talks back, in its own voice.** When a task finishes or needs your reply, Nebula reads its answer aloud in **Alan**, a British voice from [Piper](https://github.com/rhasspy/piper) (open source, runs on your PC, not Windows' voices). When it needs your approval, it says what for.
- **A butler's manners.** The agent addresses you as "sir", keeps its replies short and spoken-friendly, and the HUD window greets you by the time of day.

The voice downloads once, the first time Nebula speaks (about 85 MB: the Piper engine from its GitHub release and the voice from Piper's Hugging Face page, each checked against a fixed SHA-256 before it's used), into `%LOCALAPPDATA%\Nebula\voice`; after that it speaks offline. Piper needs Microsoft's Visual C++ runtime, so Nebula carries those three files (msvcp140, vcruntime140, vcruntime140_1, from Visual Studio's redistributable folder) and puts them next to the engine; you don't have to install anything. Jarvis > **Hear it** plays a sample. Listening uses Windows voice typing (Win+H): Nebula itself never records or sends audio, but Windows voice typing may use Microsoft's online speech recognition, depending on your Windows privacy settings.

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

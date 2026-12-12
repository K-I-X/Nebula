# What leaves your PC

Nebula itself sends nothing about you over the internet. It has no telemetry and no account. The one request it makes on its own is the update check (below). Its only network listener is the control server on `127.0.0.1` (this PC only), protected by a random token.

The AI does leave your PC. Nebula runs the agent CLI you picked (Claude Code or Codex), and that CLI sends the conversation to its company to be answered. Everything below goes to **Anthropic** (Claude) or **OpenAI** (ChatGPT), under your own account and their terms.

## The update check

The app asks GitHub for the latest release of Nebula after it starts and then every 6 hours: one HTTPS request to `api.github.com/repos/K-I-X/Nebula/releases/latest` (or `/releases` when **Include beta versions** is on). The request carries no identifiers. It has no user ID, install ID or settings, and no information about your PC beyond what any HTTPS request carries (your IP address and the fixed user agent `Nebula-update-check`). It repeats the cached ETag so an unchanged answer costs nothing.

Downloading an update happens only when you press **Install**, and only from that release's own files on GitHub.

To turn it off, clear **Settings > Updates > Check for updates automatically**. **Check now** still works when you press it. The `reach` command-line tool never checks.

## The Jarvis voice

With Jarvis mode on, the first time Nebula speaks it downloads the Piper speech engine from Piper's GitHub release (`github.com/rhasspy/piper`) and the "Alan" voice from Piper's Hugging Face page (`huggingface.co/rhasspy/piper-voices`): three HTTPS requests, about 85 MB. The files are checked against fixed SHA-256 hashes and kept in `voice` in Nebula's folder. After that, speech is made on your PC and nothing is sent. Listening uses Windows' offline speech recognizer on your PC (see "The microphone" below); Nebula doesn't record or send audio.

## The Microsoft voice

Only if you pick Voice > Microsoft neural. Each sentence Nebula speaks is sent to Microsoft's Azure Speech service (`<your region>.tts.speech.microsoft.com`) with your key, and the spoken audio comes back. Microsoft's Azure terms apply. Your key and region are kept only in `config.json`, and the key is never shown again in the app. Switch back to Alan and nothing is sent.

## The Gemini voice

Only if you pick Voice > Gemini. Each sentence Nebula speaks is sent to Google (`generativelanguage.googleapis.com`) with your API key, and the spoken audio comes back. Google's terms for the Gemini API apply (on the free tier Google may use what you send to improve its products). Your key is kept only in `config.json` and is never shown again in the app. Switch back to Alan and nothing is sent.

## The phone dashboard

Off until you switch it on in Jarvis > Phone. Then Nebula listens on port 7431 on your PC's network and answers only addresses on private networks (home and office ranges). A phone gets in with the 6-digit code shown in Settings (new each time you switch it on) and then sees the open task's messages, the queue and any approval waiting. The page and its traffic are plain HTTP on your local network.

## iPhone calls (Twilio)

Off until you switch on Settings > iPhone calls and give it your own Twilio account. Then:

- **Cloudflare.** Nebula downloads Cloudflare's tunnel program once from its GitHub release (`github.com/cloudflare/cloudflared`, about 55 MB, checked against a fixed SHA-256 hash, kept in `cloudflared` in Nebula's folder). It runs a free "quick tunnel" that gives a random public `trycloudflare.com` address to a small web server on your PC. That server answers only requests that carry a valid Twilio signature made with your auth token; anything else gets "forbidden". The call's TwiML (what Nebula says, and what you said) passes through Cloudflare.
- **Twilio** gets your Account SID and auth token (to sign in), your Twilio number and your phone number. When Nebula calls you it tells Twilio why: the reply, approval or timer it would have read aloud, which Twilio speaks with its own voice. On a call, Twilio hears your voice and turns it into text (its speech recognition), and that text runs on your PC as a command. Nebula also points your Twilio number's incoming-call address at its tunnel. Twilio bills your account for numbers and minutes.
- **Kept on your PC:** the auth token and the PIN are stored in Nebula's `config.json` and never shown again in the app. Calls into Nebula are accepted only from your phone number and only after the keypad PIN (three wrong tries hang up).

Switching iPhone calls off stops the tunnel.

## Nebula Code

Nebula Code starts the Claude Code or Codex program installed on your PC, in the folder you pick, signed in with your own account. It sends your messages and the files, search results and command output it looks at in that folder to Anthropic (Claude Code) or OpenAI (Codex), under that account's terms. **Open in terminal** starts the same program in a terminal window. Nebula keeps the folder path and your model and mode choice on the PC (in the app's local storage) and keeps the conversation in memory only. Commands you start with `!` run on your PC in that folder; their output goes to the agent with your next message.

## The microphone

Muted until you unmute it. Then Windows' built-in speech recognizer (System.Speech, offline) listens to the microphone and turns each sentence into text, which Nebula runs as a command (it goes to the agent like a typed task). Nebula doesn't record or keep audio, and no audio is sent anywhere. Mute closes the microphone.

## Knowledge folders

Nebula reads only the folders you add in Jarvis > Knowledge, on your PC. When a task searches them, the matching snippets and any file the agent reads go to Claude or ChatGPT as part of that task (or stay on your PC with Local).

## The Local agent

With Local chosen, the agent runs on Ollama on your PC: tasks, screenshots and memory stay on your PC.

## Memory

Facts you or the agent save are kept in `memory.json` in Nebula's folder and added to the instructions of every task, so they are sent to Claude or ChatGPT with each task. Delete them in Jarvis > Memory.

## Sent to the AI company

| What | When | Notes |
|---|---|---|
| Your task and your replies | Every task | Exactly what you type. |
| The system prompt | Every task | Includes the date and time, Windows version, screen sizes and scaling, the Speed setting, which Office apps are installed, and the **names** of open apps (for example "excel, notepad"). Window titles are left out. |
| Screenshots | When the agent takes one | A JPEG of a window, a region or the whole screen, 1280 px on the long edge unless the agent asks for more (at most 4096). Anything visible there goes too, including other windows that overlap it. |
| Text read from apps | When the agent reads controls (`ui find`, `inspect`, `read`) | Control names and values, such as a document's text, a form's fields or a list's items. |
| Window list | When the agent lists windows (`apps list`) | Titles, app names and positions of open windows. Titles can contain file names, email subjects or page titles. |
| Results of actions | After each action | Short text such as "clicked e7" or "typed 12 characters". |
| Attached files and pictures | Tasks you attach them to, and every task in a project with files | Readable files' text (up to 40,000 characters each) and the pictures themselves. |
| Personalize and project instructions | Every task (project ones in that project) | Your personality choice, what you wrote about yourself and how to answer, and the project's instructions. |
| Approval cards | When an approval is asked for | What the agent wrote on the card. Your answer goes back as text (Approved, Denied, or your edited content). The card's screenshot stays on your PC. |

What each company keeps, for how long and whether it trains on it depends on your plan and settings with them. See Anthropic's and OpenAI's privacy policies. The CLIs may also send their own usage data. Claude Code and Codex document how to turn that off.

## Kept on your PC only

- **Run logs** in `<Nebula home>\runs\<id>\`: every step, message and approval with timestamps (`ui.jsonl`), the agent's raw output (`events.jsonl`), the prompt used (`system.md`), and step and approval screenshots. Delete a folder to delete that run.
- **Settings**: `config.json` (Speed, port, update settings, skipped versions and the last check time), `brain.txt` (Claude or ChatGPT), `update-cache.json` (GitHub's last answer and its ETag).
- **The control-server tokens**: `mcp.json` (the app's token, new on every launch) and `token` (the `reach` command-line server's token, kept until you delete it). Neither is sent anywhere.
- **Projects**: `projects.json` (names, instructions and file paths). **Pasted pictures**: `attachments\`. **Personalize** and the Gemini and Azure keys: `config.json`.
- **Temporary chats** are deleted from `runs\` when you start another task or restart Nebula, and are never written to memory.
- **Your sign-ins**: Nebula never sees your Anthropic or OpenAI password or tokens. The CLIs store them in their own folders.

`<Nebula home>` is `%LOCALAPPDATA%\Nebula` for the app and `%USERPROFILE%\.reach` for the `reach` command-line tool, unless `REACH_HOME` is set.

## How to send less

- Close or minimise windows you don't want in a screenshot before you start a task.
- Ask for tasks in specific apps ("in Notepad, ..."). The agent then mostly reads that app's controls instead of taking full-screen screenshots.
- Press **Stop** or **Ctrl+Alt+Esc** at any time. Nothing more is read or sent after that.

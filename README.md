# Nebula

A basic AI assistant for Windows. You chat with Claude or ChatGPT in Nebula's own window. There are no API keys: Nebula runs the official Claude Code or Codex program that you have signed in to, so your own Claude or ChatGPT plan pays for it. The idea comes from [Reach](https://github.com/carbongotfound/reach).

## Set up (once)

| AI | Install | Sign in |
|---|---|---|
| Claude | [Claude Code](https://claude.com/claude-code) | Run `claude` in a terminal once and sign in with your Claude account. |
| ChatGPT | `npm install -g @openai/codex` | Run `codex login` and sign in with your ChatGPT account. |

Then open `Nebula.exe`. Pick Claude or ChatGPT with the switch in the message box. If its program is missing or not signed in, Nebula says so and offers **Check again**.

## What it does

- Chats with Claude or ChatGPT. Replies stream in, and you can stop one with **Stop** or Esc.
- Spaces in the sidebar: Coding, Study & School, Work & Productivity, Roblox Studio, Game Development and Animation. Each tells the AI what kind of help you want and has its own suggestions. They only change the chat: Nebula can't open Roblox Studio or other apps, so you copy its code in yourself.
- Keeps each conversation's memory: a follow-up continues the same session.
- Saves chats on this PC only, in `%AppData%\Nebula\chats.json`. Delete a chat with ×.
- Follows the Windows light or dark setting, or pick one in Settings. Settings also shows whether Claude and ChatGPT are set up.

## Safety

- The AI only chats. Its tools are turned off (Claude runs with `--tools ""`, Codex with a read-only sandbox), and it runs in an empty folder, so it can't read or change your files.
- Your own Claude Code settings, hooks and plugins are left out of Nebula's chats.
- Nebula listens only on this PC (127.0.0.1), and only Nebula's own window can use it: other programs and websites are refused.
- Nebula sends nothing anywhere itself. Your messages go to Anthropic or OpenAI through their own program.

## Known limits

- **ChatGPT is not tested yet.** The Codex part is tested with a stand-in program but not with a real ChatGPT account. Codex shows a reply all at once when it's finished instead of word by word. The app marks it "not tested yet".
- **Not yet run on real Windows.** It's built and tested on Linux. The Claude part was tested with the real Claude Code program.
- Usage counts against your Claude or ChatGPT plan's limits.
- The exe is unsigned, so Windows SmartScreen warns the first time: **More info** → **Run anyway**.
- Windows 10 needs the WebView2 runtime (Windows 11 has it).
- Nebula draws its own title bar. Drag the window by the top strip or the Nebula name; resize it from the sides or bottom (not the top edge).

## Build

Needs Go 1.24.

```bash
GOOS=windows GOARCH=amd64 go build -trimpath -ldflags "-s -w -H windowsgui" -o Nebula.exe .
```

```bash
go test ./...
node ui/markdown_test.mjs
```

On Linux or Mac, `go run .` serves the same page at a local address for development.

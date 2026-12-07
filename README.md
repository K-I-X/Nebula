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
- Spaces in the sidebar, each with its own suggestions. In most of them, Nebula with Claude does the work itself and lists each step in its reply:

| Space | What Nebula does |
|---|---|
| Roblox Studio | Builds in your open Studio place: parts, scripts, playtests, reading Output and fixing errors. |
| Coding, Game Development | Writes and edits the code in a folder you choose. |
| Work & Productivity | Writes documents, plans and lists as files in a folder you choose. |
| Animation | Makes cartoons and show episodes in your open Blender: a show bible that keeps characters the same across episodes, a script and shot list per episode, cartoon characters and sets, a camera per shot, animation, and the finished MP4 in your show folder. Also teaser trailers (10 to 20 seconds) and trailers (30 to 90 seconds), cut together with title and text cards. No voices or music. |
| Study & School | Chats and teaches step by step. |

  With ChatGPT picked, every space only chats.
- Keeps each conversation's memory: a follow-up continues the same session.
- Saves chats on this PC only, in `%AppData%\Nebula\chats.json`. Delete a chat with ×.
- Follows the Windows light or dark setting, or pick one in Settings. Settings also shows whether Claude and ChatGPT are set up.

### Connect Roblox Studio (once)

Update Studio. Open the Assistant, then its menu > **Manage MCP Servers** (**Settings > MCP Servers** in newer versions) and turn on **Enable Studio as MCP server**. Keep your place open in Studio while Nebula works. Nebula starts Studio's own MCP launcher (`%LOCALAPPDATA%\Roblox\mcp.bat`) itself, so Quick connect isn't needed; it also uses a Studio server set up for Claude Code or Claude Desktop. The Roblox Studio page says whether it's found.

### Connect Blender (once)

Install the free [Blender MCP add-on](https://github.com/ahujasid/blender-mcp) and [uv](https://docs.astral.sh/uv/), turn the add-on on in Blender and click **Connect** in its sidebar panel, then run this once in a terminal:

```bash
claude mcp add blender -- uvx blender-mcp
```

### Character voices (optional)

In **Settings > Character voices**, paste an API key from your [ElevenLabs](https://elevenlabs.io) account (Developers > API Keys). In the Animation space Nebula then designs an original voice for each character, saves each character's voice in the show bible, records every line into the show folder's `voices` folder with acting cues like [excited] or [whispers], places the lines on Blender's timeline and lip-syncs the mouth. ElevenLabs' free plan has a small monthly limit; more costs money. Nebula won't imitate real actors or existing characters.

## Safety

- Outside the working spaces, and always with ChatGPT, the AI only chats: its tools are off (Claude runs with `--tools ""`, Codex with a read-only sandbox) and it runs in an empty folder, so it can't read or change your files.
- In Coding, Game Development and Work, Claude can only read, create and edit files inside the folder you chose. Claude Code itself refuses anything outside it, and Nebula gives it no tool that runs programs or deletes files. Nebula won't accept a whole drive or your user folder.
- The ElevenLabs key is kept in `%AppData%\Nebula\secrets.json`, used only for calls to ElevenLabs, and never shown back in the window. Voice lines are only saved inside the show folder.
- In Roblox Studio and Animation, Claude gets only that app's connection. It's told to ask before deleting or replacing your work; Studio's changes can be undone with Ctrl+Z.
- Your own Claude Code settings, hooks and plugins are left out of Nebula's chats.
- Nebula listens only on this PC (127.0.0.1), and only Nebula's own window can use it: other programs and websites are refused.
- Nebula sends nothing anywhere itself. Your messages go to Anthropic or OpenAI through their own program.

## Known limits

- **ChatGPT is not tested yet.** The Codex part is tested with a stand-in program but not with a real ChatGPT account. Codex shows a reply all at once when it's finished instead of word by word. The app marks it "not tested yet".
- **Not yet run on real Windows.** It's built and tested on Linux. The Claude part was tested with the real Claude Code program.
- **Roblox Studio and Blender are not tested with the real apps yet.** They were tested with the real Claude Code program and a stand-in for Studio's connection. How well a game turns out depends on Claude and on what you ask for: big games take many requests, and Nebula never copies existing games.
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

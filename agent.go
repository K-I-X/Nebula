package main

// The AI runs as the user's own signed-in command-line program (Claude Code or Codex), the way Reach does it,
// so their Claude or ChatGPT subscription pays for it and no API key is needed. Tools are off: it only chats.

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

const systemPrompt = "You are Nebula, a helpful AI assistant in a desktop chat app. Answer clearly and to the point, and use Markdown for code and lists. You cannot see or change the user's files or computer."

// The spaces in the sidebar: each adds focus to the system prompt. "" is a plain chat.
var modes = map[string]string{
	"":          "",
	"coding":    "The user wants help with programming. Give complete, working code in fenced blocks with the language named, explain it briefly, and point out bugs and edge cases.",
	"study":     "The user is studying. Explain step by step at a level a school student follows, use short examples, and help them understand rather than only handing over homework answers.",
	"work":      "The user wants help with work and productivity: emails, plans, summaries, to-do lists. Be concise and practical, and use lists or tables where they help.",
	"roblox":    "The user is building in Roblox Studio. Write Luau for current Roblox APIs, say whether each script is a Script, LocalScript or ModuleScript and where it goes, and keep the server in charge of anything players could exploit. You can't open Studio: the user pastes your code in.",
	"gamedev":   "The user is making a game. Help with game design, mechanics, code and engines such as Godot, Unity and Unreal; ask which engine they use when it matters.",
	"animation": "The user is working on animation. Help with storyboards, timing, keyframes, the principles of animation and tools such as Blender, with concrete frame counts and steps.",
}

func chatSystem(mode string) string { return strings.TrimSpace(systemPrompt + " " + modes[mode]) }

// One piece of a reply, sent to the window as a line of JSON.
type event struct {
	Text    string `json:"text,omitempty"`
	Session string `json:"session,omitempty"`
	Error   string `json:"error,omitempty"`
	Step    string `json:"step,omitempty"` // something the AI did, like "Wrote main.lua"
}

type agent struct {
	ID, Name, Program, Install string
	Tested                     bool
	args                       func(session, system string, act action) []string
	parse                      func(line []byte, emit func(event))
	signedIn                   func(ctx context.Context, exe string) bool
}

var agents = map[string]agent{
	"claude": {
		ID: "claude", Name: "Claude", Program: "claude", Tested: true,
		Install: "Install Claude Code from claude.com/claude-code, then run claude in a terminal once and sign in.",
		args: func(session, system string, act action) []string {
			// --setting-sources project keeps the user's own Claude Code hooks, plugins and settings out of the chat,
			// and --strict-mcp-config their MCP servers, except the one a space hands over in act.MCPConfig.
			a := []string{"-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--tools", act.Tools,
				"--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "project", "--system-prompt", system}
			if act.Tools != "" {
				a = append(a, "--permission-mode", "acceptEdits") // edits inside the folder go ahead; anything else is refused
			}
			if act.MCPConfig != "" {
				a = append(a, "--mcp-config", act.MCPConfig, "--allowedTools", act.Allow)
			}
			if session != "" {
				a = append(a, "--resume", session)
			}
			return a
		},
		parse: parseClaude,
		signedIn: func(ctx context.Context, exe string) bool {
			out, err := command(ctx, exe, "auth", "status").Output()
			var s struct{ LoggedIn bool }
			return err == nil && json.Unmarshal(out, &s) == nil && s.LoggedIn
		},
	},
	"codex": {
		ID: "codex", Name: "ChatGPT", Program: "codex",
		Install: "Install the Codex CLI (npm install -g @openai/codex), then run codex login and sign in with ChatGPT.",
		args: func(session, _ string, _ action) []string {
			a := []string{"exec", "--json", "--skip-git-repo-check", "--sandbox", "read-only", "--ignore-user-config"}
			if session != "" {
				a = append(a, "resume", session)
			}
			return append(a, "-") // the message comes on stdin
		},
		parse: parseCodex,
		signedIn: func(ctx context.Context, exe string) bool {
			return command(ctx, exe, "login", "status").Run() == nil
		},
	},
}

// Claude Code's stream-json: text arrives in pieces as stream events; the result line says if it failed.
func parseClaude(line []byte, emit func(event)) {
	var m struct {
		Type, Subtype, Result string
		SessionID             string `json:"session_id"`
		IsError               bool   `json:"is_error"`
		Event                 struct {
			Type         string
			Delta        struct{ Type, Text string }
			ContentBlock struct{ Type string } `json:"content_block"`
		}
		Message struct {
			Content []struct {
				Type, Name string
				Input      json.RawMessage
				IsError    bool            `json:"is_error"`
				Content    json.RawMessage // a tool's result: text, or a list of parts
			}
		}
	}
	if json.Unmarshal(line, &m) != nil {
		return
	}
	switch {
	case m.Type == "system" && m.Subtype == "init":
		emit(event{Session: m.SessionID})
	case m.Type == "stream_event" && m.Event.Type == "content_block_delta" && m.Event.Delta.Type == "text_delta":
		emit(event{Text: m.Event.Delta.Text})
	case m.Type == "stream_event" && m.Event.Type == "content_block_start" && m.Event.ContentBlock.Type == "text":
		emit(event{Text: "\n\n"}) // text after a tool step starts a new paragraph
	case m.Type == "assistant":
		for _, c := range m.Message.Content {
			if c.Type == "tool_use" {
				emit(event{Step: describeTool(c.Name, c.Input)})
			}
		}
	case m.Type == "user":
		for _, c := range m.Message.Content {
			if c.Type == "tool_result" && c.IsError {
				emit(event{Step: "That didn't work: " + short(toolText(c.Content), 160)})
			}
		}
	case m.Type == "result" && m.IsError:
		emit(event{Error: firstNonEmpty(m.Result, "Claude stopped with an error ("+m.Subtype+").")})
	}
}

// Codex's --json events: the reply comes whole, as an agent_message item.
func parseCodex(line []byte, emit func(event)) {
	var m struct {
		Type, Message string
		ThreadID      string `json:"thread_id"`
		Item          struct{ Type, Text string }
		Error         struct{ Message string }
	}
	if json.Unmarshal(line, &m) != nil {
		return
	}
	switch m.Type {
	case "thread.started":
		emit(event{Session: m.ThreadID})
	case "item.completed":
		if m.Item.Type == "agent_message" {
			emit(event{Text: m.Item.Text})
		}
	case "turn.failed", "error":
		emit(event{Error: firstNonEmpty(m.Error.Message, m.Message, "ChatGPT stopped with an error.")})
	}
}

func toolText(raw json.RawMessage) string {
	var s string
	if json.Unmarshal(raw, &s) == nil {
		return s
	}
	var parts []struct{ Text string }
	json.Unmarshal(raw, &parts)
	for _, p := range parts {
		s += p.Text
	}
	return s
}

func short(s string, n int) string {
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}

func firstNonEmpty(s ...string) string {
	for _, v := range s {
		if strings.TrimSpace(v) != "" {
			return v
		}
	}
	return ""
}

// find locates the program: on PATH, or where its installers put it (an app started from the Start menu
// doesn't always see PATH changes made after sign-in).
func (a agent) find() (string, error) {
	if p, err := exec.LookPath(a.Program); err == nil {
		return p, nil
	}
	home, _ := os.UserHomeDir()
	roaming, _ := os.UserConfigDir()
	for _, p := range []string{
		filepath.Join(home, ".local", "bin", a.Program+".exe"),
		filepath.Join(roaming, "npm", a.Program+".cmd"),
	} {
		if _, err := os.Stat(p); err == nil {
			return p, nil
		}
	}
	return "", errors.New(a.Name + " isn't set up on this PC. " + a.Install)
}

type agentStatus struct {
	ID, Name, Problem string
	Tested            bool
}

func (a agent) status(ctx context.Context) agentStatus {
	s := agentStatus{ID: a.ID, Name: a.Name, Tested: a.Tested}
	exe, err := a.find()
	if err != nil {
		s.Problem = err.Error()
	} else if ctx, cancel := context.WithTimeout(ctx, 20*time.Second); !a.signedIn(ctx, exe) {
		s.Problem = a.Name + " is installed but not signed in. " + a.Install
		cancel()
	} else {
		cancel()
	}
	return s
}

// run sends one message and streams the reply to emit. Stopping (ctx cancelled) ends the program and isn't an error.
func (a agent) run(ctx context.Context, dir, session, system, prompt string, act action, emit func(event)) {
	exe, err := a.find()
	if err != nil {
		emit(event{Error: err.Error()})
		return
	}
	if a.ID == "codex" && session == "" {
		// shortcut: Codex exec has no system-prompt flag we've tested, so the instructions open the first message.
		prompt = system + "\n\n" + prompt
	}
	cmd := command(ctx, exe, a.args(session, system, act)...)
	cmd.Dir = dir
	cmd.Stdin = strings.NewReader(prompt) // stdin, not an argument: no quoting problems and no length limit
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	out, err := cmd.StdoutPipe()
	if err == nil {
		err = cmd.Start()
	}
	if err != nil {
		emit(event{Error: "Couldn't start " + a.Name + ": " + err.Error()})
		return
	}
	failed := false
	sc := bufio.NewScanner(out)
	sc.Buffer(make([]byte, 64*1024), 32<<20)
	for sc.Scan() {
		a.parse(sc.Bytes(), func(e event) {
			failed = failed || e.Error != ""
			emit(e)
		})
	}
	err = cmd.Wait()
	if ctx.Err() == nil && err != nil && !failed {
		msg := strings.TrimSpace(stderr.String())
		if len(msg) > 600 {
			msg = "…" + msg[len(msg)-600:]
		}
		emit(event{Error: a.Name + " stopped with an error. " + firstNonEmpty(msg, err.Error())})
	}
}

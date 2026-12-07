package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeClaudeConfig(t *testing.T, cfg string) {
	dir := t.TempDir()
	t.Setenv("CLAUDE_CONFIG_DIR", dir)
	if err := os.WriteFile(filepath.Join(dir, ".claude.json"), []byte(cfg), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestFindsStudioAndBlender(t *testing.T) {
	writeClaudeConfig(t, `{"mcpServers":{"github":{"command":"gh"},"Roblox Studio":{"command":"studio.exe","args":["--stdio"]}},
		"projects":{"C:/game":{"mcpServers":{"blender":{"command":"uvx","args":["blender-mcp"]}}}}}`)
	if n, s, ok := findMCP(spaces["roblox"].MCP); !ok || n != "Roblox Studio" || !strings.Contains(string(s), "studio.exe") {
		t.Fatalf("roblox: %q %s %v", n, s, ok)
	}
	if n, _, ok := findMCP(spaces["animation"].MCP); !ok || n != "blender" {
		t.Fatalf("blender (a project's server): %q %v", n, ok)
	}
	if got := mcpToolPrefix("Roblox Studio"); got != "mcp__Roblox_Studio" {
		t.Fatal(got)
	}
	writeClaudeConfig(t, `{"mcpServers":{"github":{"command":"gh"}}}`)
	if _, _, ok := findMCP(spaces["roblox"].MCP); ok {
		t.Fatal("found a Studio server that isn't there")
	}
}

func TestPrepare(t *testing.T) {
	data := t.TempDir()
	// ChatGPT only chats, even in a space that acts.
	if system, _, act, err := prepare("codex", "roblox", "", data); err != nil || act != (action{}) || !strings.Contains(system, "paste") {
		t.Fatalf("codex: %v %+v %q", err, act, system)
	}
	// A folder space works in the folder, with file tools and nothing that runs programs.
	proj := t.TempDir()
	_, dir, act, err := prepare("claude", "coding", proj, data)
	if err != nil || dir != proj || act.Tools != "Read,Write,Edit,Glob,Grep" || act.MCPConfig != "" {
		t.Fatalf("coding: %v %q %+v", err, dir, act)
	}
	args := strings.Join(agents["claude"].args("", "sys", act), " ")
	if !strings.Contains(args, "--tools Read,Write,Edit,Glob,Grep") || !strings.Contains(args, "--permission-mode acceptEdits") || strings.Contains(args, "Bash") {
		t.Fatalf("coding args: %s", args)
	}
	home, _ := os.UserHomeDir()
	for _, bad := range []string{"", "relative/dir", filepath.Join(proj, "missing"), home, "/"} {
		if _, _, _, err := prepare("claude", "work", bad, data); err == nil {
			t.Errorf("folder %q should be refused", bad)
		}
	}
	// Studio not connected: the setup steps come back as the error.
	writeClaudeConfig(t, `{}`)
	if _, _, _, err := prepare("claude", "roblox", "", data); err == nil || !strings.Contains(err.Error(), "Enable Studio as MCP server") {
		t.Fatalf("missing studio: %v", err)
	}
	// Studio connected: only that server is handed over, and its tools are allowed.
	writeClaudeConfig(t, `{"mcpServers":{"other":{"command":"x"},"Roblox Studio":{"command":"studio.exe"}}}`)
	_, _, act, err = prepare("claude", "roblox", "", data)
	if err != nil || act.Allow != "mcp__Roblox_Studio" || act.Tools != "" {
		t.Fatalf("studio: %v %+v", err, act)
	}
	b, _ := os.ReadFile(act.MCPConfig)
	var cfg struct{ MCPServers map[string]json.RawMessage }
	if json.Unmarshal(b, &cfg) != nil || len(cfg.MCPServers) != 1 || cfg.MCPServers["Roblox Studio"] == nil {
		t.Fatalf("mcp config: %s", b)
	}
	if args := strings.Join(agents["claude"].args("", "sys", act), " "); !strings.Contains(args, "--mcp-config "+act.MCPConfig+" --allowedTools mcp__Roblox_Studio") {
		t.Fatalf("studio args: %s", args)
	}
}

func TestAnimationUsesBlenderAndTheShowFolder(t *testing.T) {
	writeClaudeConfig(t, `{"mcpServers":{"blender":{"command":"uvx","args":["blender-mcp"]}}}`)
	show := t.TempDir()
	if _, _, _, err := prepare("claude", "animation", "", t.TempDir()); err == nil {
		t.Fatal("animation needs a show folder")
	}
	system, dir, act, err := prepare("claude", "animation", show, t.TempDir())
	if err != nil || dir != show || act.Tools == "" || act.Allow != "mcp__blender" || !strings.Contains(system, "show.md") || !strings.Contains(system, "A teaser") {
		t.Fatalf("%v %q %+v", err, dir, act)
	}
	args := strings.Join(agents["claude"].args("", system, act), " ")
	if !strings.Contains(args, "--tools Read,Write,Edit,Glob,Grep") || !strings.Contains(args, "--allowedTools mcp__blender") {
		t.Fatalf("args: %s", args)
	}
}

func TestClaudeSteps(t *testing.T) {
	var got []event
	for _, line := range []string{
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Write","input":{"file_path":"C:\\game\\main.lua","content":"x"}}]}}`,
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__Roblox_Studio__run_code","input":{"command":"print(1)"}}]}}`,
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__blender__get_scene_info","input":{}}]}}`,
		`{"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__studio__some_new_tool","input":{}}]}}`,
		`{"type":"user","message":{"content":[{"type":"tool_result","is_error":true,"content":[{"type":"text","text":"Claude requested permissions to write to /etc/x"}]}]}}`,
		`{"type":"stream_event","event":{"type":"content_block_start","index":2,"content_block":{"type":"text","text":""}}}`,
	} {
		parseClaude([]byte(line), func(e event) { got = append(got, e) })
	}
	want := []event{{Step: "Writing main.lua"}, {Step: "Ran code in Studio"}, {Step: "Looked at the Blender scene"}, {Step: "Some new tool"},
		{Step: "That didn't work: Claude requested permissions to write to /etc/x"}, {Text: "\n\n"}}
	if len(got) != len(want) {
		t.Fatalf("got %+v", got)
	}
	for i := range want {
		if got[i] != want[i] {
			t.Errorf("event %d: got %+v want %+v", i, got[i], want[i])
		}
	}
}

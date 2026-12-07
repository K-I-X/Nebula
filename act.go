package main

// Spaces where Nebula does the work itself instead of only chatting. Claude gets tools for that space only:
// Roblox Studio and Blender through the connection the user set up in Claude Code (an MCP server), and the
// folder spaces through file tools that can't leave the folder the user picked, run programs or delete files.

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// action is what a reply may do. The zero value only chats.
type action struct {
	Tools     string // built-in Claude Code tools, e.g. "Read,Write,Edit,Glob,Grep"
	MCPConfig string // file holding the one MCP server this space uses
	Allow     string // the MCP server's tools, allowed without asking
}

type space struct {
	Prompt, Setup string
	MCP           *regexp.Regexp // which of the user's MCP servers this space uses
	Folder        bool           // works in a folder the user picks
}

const folderPrompt = "You are working in the user's folder (your current directory) with tools to read, create and edit files there, and only there. Do the work yourself: write complete, working files instead of only showing code in the chat. You can't run programs, install packages or delete files, so when something needs running, give the user the exact command. Don't change files the user didn't ask about. When you finish, list the files you wrote and how to use the result."

var spaces = map[string]space{
	"roblox": {
		MCP: regexp.MustCompile(`(?i)roblox|studio`),
		Setup: "Nebula isn't connected to Roblox Studio yet. In Studio, open the Assistant, then its menu > Manage MCP Servers (Settings > MCP Servers in newer versions). " +
			"Turn on Enable Studio as MCP server, and under Quick connect turn on Claude Code. Keep your place open in Studio, then click Check again.",
		Prompt: "You are connected to the user's open Roblox Studio place through the Roblox Studio tools. Do the work yourself with those tools instead of telling the user what to do: " +
			"build and arrange parts and models, write Scripts, LocalScripts and ModuleScripts in the right services, then playtest, read the output and fix errors until it works. " +
			"Use current Luau and Roblox APIs, and keep the server in charge of anything players could exploit. Aim for a complete, polished, original game with a clear game loop, " +
			"UI, lighting and feedback, the way popular Roblox games feel, but never copy a specific existing game. Ask before deleting or replacing anything the user built. " +
			"When you finish, say briefly what you built and how to try it.",
	},
	"animation": {
		MCP: regexp.MustCompile(`(?i)blender`),
		Setup: "Nebula isn't connected to Blender yet. Install the free Blender MCP add-on (github.com/ahujasid/blender-mcp) and uv, turn the add-on on in Blender and click Connect in its sidebar panel, " +
			"then run this once in a terminal: claude mcp add blender -- uvx blender-mcp. Keep Blender open, then click Check again.",
		Prompt: "You are connected to the user's open Blender through the Blender tools. Do the work yourself with those tools: build objects, materials, lights and cameras, and set keyframes " +
			"using the principles of animation such as timing, spacing, anticipation and follow-through. Check the scene as you go. Ask before deleting anything the user made. " +
			"When you finish, say briefly what you made and how to play it back.",
	},
	"coding": {Folder: true, Prompt: folderPrompt},
	"gamedev": {Folder: true, Prompt: folderPrompt + " The user is making a game: build it in this folder for their engine (look at the files, or ask if it isn't clear), " +
		"aiming for a complete, polished, original game, never a copy of an existing one."},
	"work": {Folder: true, Prompt: "You are working in the user's folder (your current directory) with tools to read, create and edit files there, and only there. " +
		"Write the documents, plans, lists and summaries the user asks for as files, in Markdown unless they ask otherwise, with clear file names. " +
		"You can't run programs or delete files. Don't change files the user didn't ask about. When you finish, say which files you wrote."},
}

// claudeConfig is where Claude Code keeps the MCP servers added with `claude mcp add` or Studio's Quick connect.
func claudeConfig() string {
	if d := os.Getenv("CLAUDE_CONFIG_DIR"); d != "" {
		return filepath.Join(d, ".claude.json")
	}
	home, _ := os.UserHomeDir()
	return filepath.Join(home, ".claude.json")
}

// findMCP finds the user's MCP server whose name matches, in Claude Code's user settings or any project's.
func findMCP(re *regexp.Regexp) (name string, server json.RawMessage, ok bool) {
	b, err := os.ReadFile(claudeConfig())
	if err != nil {
		return "", nil, false
	}
	var c struct {
		MCPServers map[string]json.RawMessage `json:"mcpServers"`
		Projects   map[string]struct {
			MCPServers map[string]json.RawMessage `json:"mcpServers"`
		} `json:"projects"`
	}
	if json.Unmarshal(b, &c) != nil {
		return "", nil, false
	}
	lists := []map[string]json.RawMessage{c.MCPServers}
	projects := make([]string, 0, len(c.Projects))
	for p := range c.Projects {
		projects = append(projects, p)
	}
	sort.Strings(projects)
	for _, p := range projects {
		lists = append(lists, c.Projects[p].MCPServers)
	}
	for _, list := range lists {
		names := make([]string, 0, len(list))
		for n := range list {
			names = append(names, n)
		}
		sort.Strings(names)
		for _, n := range names {
			if re.MatchString(n) {
				return n, list[n], true
			}
		}
	}
	return "", nil, false
}

// mcpToolPrefix is how Claude Code names an MCP server's tools: mcp__<name with odd characters as _>.
func mcpToolPrefix(name string) string {
	return "mcp__" + regexp.MustCompile(`[^a-zA-Z0-9_-]`).ReplaceAllString(name, "_")
}

// checkFolder accepts a real folder, but not a whole drive or the user's home folder.
func checkFolder(f string) (string, error) {
	f = filepath.Clean(f)
	if !filepath.IsAbs(f) {
		return "", errors.New("Choose a folder for Nebula to work in first.")
	}
	if st, err := os.Stat(f); err != nil || !st.IsDir() {
		return "", errors.New("Nebula can't find the folder " + f + ". Choose it again.")
	}
	home, _ := os.UserHomeDir()
	if filepath.Dir(f) == f || strings.EqualFold(f, filepath.Clean(home)) {
		return "", errors.New("That folder is too big to hand over: choose a project folder inside it instead.")
	}
	return f, nil
}

// prepare works out the system prompt, the folder to run in and what the reply may do.
func prepare(agentID, mode, folder, dataDir string) (system, dir string, act action, err error) {
	sp, acts := spaces[mode]
	dir = filepath.Join(dataDir, "work") // always the same empty folder, so conversations can be resumed
	if !acts || agentID != "claude" {    // ChatGPT only chats
		return chatSystem(mode), dir, act, nil
	}
	system = systemPrompt + " " + sp.Prompt
	if sp.Folder {
		dir, err = checkFolder(folder)
		act.Tools = "Read,Write,Edit,Glob,Grep" // no Bash: it can't run programs or delete files
		return
	}
	name, server, ok := findMCP(sp.MCP)
	if !ok {
		return "", "", act, errors.New(sp.Setup)
	}
	cfg, _ := json.Marshal(map[string]any{"mcpServers": map[string]json.RawMessage{name: server}})
	act.MCPConfig = filepath.Join(dataDir, "mcp-"+mode+".json") // a file, not an argument: npm's claude.cmd mangles quotes
	if err = os.WriteFile(act.MCPConfig, cfg, 0o600); err != nil {
		return
	}
	act.Allow = mcpToolPrefix(name)
	return
}

// Friendly names for what the AI did, shown as steps in its reply.
var stepNames = map[string]string{
	"run_code": "Ran code in Studio", "insert_model": "Inserted a model from the Creator Store", "get_console_output": "Read Studio's Output",
	"start_stop_play": "Started or stopped a playtest", "run_script_in_play_mode": "Ran a playtest", "get_studio_mode": "Checked Studio's mode",
	"Glob": "Looked through the folder", "Grep": "Searched the files",
}

func describeTool(name string, input json.RawMessage) string {
	var in struct {
		FilePath string `json:"file_path"`
	}
	json.Unmarshal(input, &in)
	file := filepath.Base(strings.ReplaceAll(in.FilePath, `\`, "/"))
	switch name {
	case "Write":
		return "Writing " + file
	case "Edit", "MultiEdit":
		return "Editing " + file
	case "Read":
		return "Reading " + file
	}
	if i := strings.LastIndex(name, "__"); strings.HasPrefix(name, "mcp__") && i > 3 {
		name = name[i+2:]
	}
	if s, ok := stepNames[name]; ok {
		return s
	}
	s := strings.ReplaceAll(name, "_", " ")
	return strings.ToUpper(s[:1]) + s[1:]
}

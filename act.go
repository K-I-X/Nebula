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
	"time"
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
	Voices        bool           // gets Nebula's character voice tools when an ElevenLabs key is set
}

const folderPrompt = "You are working in the user's folder (your current directory) with tools to read, create and edit files there, and only there. Do the work yourself: write complete, working files instead of only showing code in the chat. You can't run programs, install packages or delete files, so when something needs running, give the user the exact command. Don't change files the user didn't ask about. When you finish, list the files you wrote and how to use the result."

var spaces = map[string]space{
	"roblox": {
		MCP: regexp.MustCompile(`(?i)roblox|studio`),
		Setup: "Nebula isn't connected to Roblox Studio yet. In Studio, open the Assistant, then its menu > Manage MCP Servers (Settings > MCP Servers in newer versions). " +
			"Turn on Enable Studio as MCP server and keep your place open. If Nebula still can't find it, restart Studio once, or under Quick connect turn on Claude Code or Claude Desktop. Then click Check again.",
		Prompt: "You are connected to the user's open Roblox Studio place through the Roblox Studio tools. Do the work yourself with those tools instead of telling the user what to do: " +
			"build and arrange parts and models, write Scripts, LocalScripts and ModuleScripts in the right services, then playtest, read the output and fix errors until it works. " +
			"Use current Luau and Roblox APIs, and keep the server in charge of anything players could exploit. Aim for a complete, polished, original game with a clear game loop, " +
			"UI, lighting and feedback, the way popular Roblox games feel, but never copy a specific existing game. Ask before deleting or replacing anything the user built. " +
			"When you finish, say briefly what you built and how to try it.",
	},
	"animation": {
		MCP: regexp.MustCompile(`(?i)blender`), Folder: true, Voices: true,
		Setup: "Nebula isn't connected to Blender yet. Install the free Blender MCP add-on (github.com/ahujasid/blender-mcp) and uv, turn the add-on on in Blender and click Connect in its sidebar panel, " +
			"then run this once in a terminal: claude mcp add blender -- uvx blender-mcp. Keep Blender open, then click Check again.",
		Prompt: "You make animation, cartoons and whole show episodes yourself, in the user's open Blender through the Blender tools, and you can read and write files in the user's show folder (your current directory). Work like a small animation studio:\n" +
			"1. Plan first. Keep a show bible, show.md, in the folder: the show's characters with their look, colours and personality, the world and the visual style. Read it before each episode and update it, so characters and style stay the same across episodes. For an episode, write its script and shot list (each shot's camera, action and length) to a file such as episode-01.md before building.\n" +
			"2. Build appealing cartoon characters with clear silhouettes, simple shapes and expressive faces and poses, and sets, lighting and colour that suit the mood. Keep one cartoon look: toon shading in Eevee with outlines, or Grease Pencil for 2D. Name and organise everything in collections.\n" +
			"3. Animate with the principles of animation: strong key poses, timing and spacing, anticipation, squash and stretch, follow-through, arcs and holds, at 24 fps. Give each shot its own camera with good composition, and switch cameras with timeline markers.\n" +
			"4. Check your work: look at viewport screenshots as you go and fix anything that looks off before moving on.\n" +
			"5. Output: render 1920x1080 MP4 (H.264) at 24 fps into the show folder. Render one still frame first to check the look, then the animation. If a render would keep Blender busy for long, set everything up and tell the user to press Ctrl+F12 instead.\n" +
			"6. Trailers and teasers: plan them like a studio and write the plan to a file such as trailer-01.md or teaser-01.md, with the shot list, the text cards (short, punchy lines) and the cut rhythm. " +
			"A teaser (10 to 20 seconds) hints instead of showing: a mood, a mystery, a glimpse of a character, then the title card and \"Coming soon\". " +
			"A trailer (30 to 90 seconds) has three acts: set up the world and characters, raise the stakes with faster cuts, build to one big moment, then end on the title card and a release line. " +
			"Reuse the show's characters, sets and episode shots from the show folder where they exist and make new shots where needed. Cut it together in Blender's Video Sequence Editor with title and text cards, quick cuts and fades, and render it as an MP4 into the show folder.\n" +
			"Styles: for high-energy action, use cel-shaded 3D with bold rim lights, speed lines and trails, smear and impact frames, snappy poses, tracking and whip-pan cameras, motion blur and quick cuts. " +
			"For a surreal toy-like look, use glossy plastic and felt materials, saturated colours, rounded rubbery characters and deliberately odd comedic timing. When the user names an existing show or game, " +
			"take only its genre and production qualities: design original characters, worlds, names, catchphrases and voices, never copies.\n" +
			"You can't make music: say where sound effects and music hits would go. Ask before deleting anything the user made, and never copy existing shows or characters. When you finish, say what you made, which files are in the folder and how to watch it.",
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

// desktopConfig is Claude Desktop's settings, where Studio's Quick connect and many guides add MCP servers too.
func desktopConfig() string {
	d, _ := os.UserConfigDir()
	return filepath.Join(d, "Claude", "claude_desktop_config.json")
}

// studioLauncher is the MCP launcher Roblox Studio installs on Windows. Nebula hands it to Claude itself,
// so Studio works without Quick connect.
func studioLauncher() string {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		return filepath.Join(d, "Roblox", "mcp.bat")
	}
	return ""
}

// newest is the most recently changed file matching the pattern, or "".
func newest(pattern string) (best string) {
	files, _ := filepath.Glob(pattern)
	var at time.Time
	for _, f := range files {
		if st, err := os.Stat(f); err == nil && st.ModTime().After(at) {
			best, at = f, st.ModTime()
		}
	}
	return best
}

// findMCP finds the user's MCP server whose name matches, in Claude Code's settings (user or any project's)
// or Claude Desktop's, and for Roblox Studio falls back to the launcher Studio installs.
func findMCP(re *regexp.Regexp) (name string, server json.RawMessage, ok bool) {
	var lists []map[string]json.RawMessage
	for _, f := range []string{claudeConfig(), desktopConfig()} {
		b, _ := os.ReadFile(f)
		var c struct {
			MCPServers map[string]json.RawMessage `json:"mcpServers"`
			Projects   map[string]struct {
				MCPServers map[string]json.RawMessage `json:"mcpServers"`
			} `json:"projects"`
		}
		if json.Unmarshal(b, &c) != nil {
			continue
		}
		lists = append(lists, c.MCPServers)
		projects := make([]string, 0, len(c.Projects))
		for p := range c.Projects {
			projects = append(projects, p)
		}
		sort.Strings(projects)
		for _, p := range projects {
			lists = append(lists, c.Projects[p].MCPServers)
		}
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
	if bat := studioLauncher(); re.MatchString("Roblox Studio") && bat != "" {
		if _, err := os.Stat(bat); err == nil {
			s, _ := json.Marshal(map[string]any{"command": "cmd.exe", "args": []string{"/c", bat}})
			// mcp.bat breaks on a path with spaces (a user name like "Sam Lee"): start Studio's newest StudioMCP.exe directly then.
			if exe := newest(filepath.Join(filepath.Dir(bat), "Versions", "*", "StudioMCP.exe")); strings.Contains(bat, " ") && exe != "" {
				s, _ = json.Marshal(map[string]any{"command": exe})
			}
			return "Roblox_Studio", s, true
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
		if dir, err = checkFolder(folder); err != nil {
			return
		}
		act.Tools = "Read,Write,Edit,Glob,Grep" // no Bash: it can't run programs or delete files
	}
	if sp.MCP == nil {
		return
	}
	name, server, ok := findMCP(sp.MCP)
	if !ok {
		return "", "", act, errors.New(sp.Setup)
	}
	servers := map[string]any{name: server}
	act.Allow = mcpToolPrefix(name)
	if sp.Voices {
		if readKey(dataDir) == "" {
			system += " " + noVoicesPrompt
		} else if exe, e := os.Executable(); e == nil { // Nebula itself is the voice tool: see voices.go
			servers["nebula-voices"] = map[string]any{"command": exe, "args": []string{"--voices", dir, dataDir}}
			act.Allow += "," + mcpToolPrefix("nebula-voices")
			system += " " + voicesPrompt
		}
	}
	cfg, _ := json.Marshal(map[string]any{"mcpServers": servers})
	act.MCPConfig = filepath.Join(dataDir, "mcp-"+mode+".json") // a file, not an argument: npm's claude.cmd mangles quotes
	err = os.WriteFile(act.MCPConfig, cfg, 0o600)
	return
}

const voicesPrompt = "7. Voices: you have Nebula's voice tools (the user's ElevenLabs account). Cast each character an original voice: design_voice from a description " +
	"(age, energy, pitch, accent, personality, how they talk), then save_voice, and write each character's voice_id into show.md so they always sound the same. " +
	"Never imitate a real actor or an existing character's voice, and keep catchphrases, nicknames and names from existing shows and games out of the lines. Record each line with speak into the voices folder (file names like ep01-s03-bop-01.mp3) and direct the acting " +
	"with audio tags such as [excited], [whispers], [laughs], [shouting] or [sighs]. Put the lines on the Video Sequence Editor timeline at the right frames, time the animation to them, " +
	"and lip sync: drive the mouth from the audio (for example a mouth-open shape key from Bake Sound to F-Curves), with blinks and expressions on the acting beats."

const noVoicesPrompt = "Voices aren't set up: the user can add an ElevenLabs key in Nebula's Settings for character voices. Until then, write the dialogue into the script and shot list and say where each line goes."

// Friendly names for what the AI did, shown as steps in its reply.
var stepNames = map[string]string{
	"run_code": "Ran code in Studio", "insert_model": "Inserted a model from the Creator Store", "get_console_output": "Read Studio's Output",
	"start_stop_play": "Started or stopped a playtest", "run_script_in_play_mode": "Ran a playtest", "get_studio_mode": "Checked Studio's mode",
	"Glob": "Looked through the folder", "Grep": "Searched the files",
	"execute_blender_code": "Worked in Blender", "get_scene_info": "Looked at the Blender scene", "get_object_info": "Looked at an object in Blender",
	"get_viewport_screenshot": "Checked how the scene looks",
	"design_voice":            "Designed a voice", "save_voice": "Saved a voice", "speak": "Recorded a line", "list_voices": "Looked through the voices",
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

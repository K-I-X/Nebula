package main

// Character voices for the Animation space, through the user's own ElevenLabs account. Claude Code starts
// Nebula as `Nebula --voices <show folder> <data folder>`: a small MCP server whose tools design voices and
// record lines as MP3s inside the show folder. The API key stays in Nebula's data folder (secrets.json).

import (
	"bufio"
	"bytes"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
)

var elevenBase = "https://api.elevenlabs.io" // tests point this at a stand-in

// secrets.json holds the ElevenLabs key; only Nebula reads it, and the page never gets it back.
func readKey(dataDir string) string {
	var s struct{ ElevenLabs string }
	b, _ := os.ReadFile(filepath.Join(dataDir, "secrets.json"))
	json.Unmarshal(b, &s)
	return s.ElevenLabs
}

func writeKey(dataDir, key string) error {
	b, _ := json.Marshal(map[string]string{"ElevenLabs": key})
	return os.WriteFile(filepath.Join(dataDir, "secrets.json"), b, 0o600)
}

func eleven(key, method, path string, body any) ([]byte, error) {
	var r io.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		r = bytes.NewReader(b)
	}
	req, _ := http.NewRequest(method, elevenBase+path, r)
	req.Header.Set("xi-api-key", key)
	req.Header.Set("Content-Type", "application/json")
	res, err := (&http.Client{Timeout: 3 * time.Minute}).Do(req)
	if err != nil {
		return nil, errors.New("couldn't reach ElevenLabs: " + err.Error())
	}
	defer res.Body.Close()
	out, _ := io.ReadAll(io.LimitReader(res.Body, 64<<20))
	if res.StatusCode >= 300 {
		return nil, fmt.Errorf("ElevenLabs said %s: %s", res.Status, short(string(out), 400))
	}
	return out, nil
}

// checkKey refuses a key ElevenLabs says is wrong. A key limited to some permissions may not read the account,
// so only a clear "invalid key" answer counts as wrong.
func checkKey(key string) error {
	_, err := eleven(key, "GET", "/v1/user", nil)
	if err != nil && (strings.Contains(err.Error(), "invalid_api_key") || strings.Contains(err.Error(), "Invalid API key")) {
		return errors.New("ElevenLabs doesn't accept that key. Copy it again from elevenlabs.io > Developers > API Keys.")
	}
	if err != nil && strings.Contains(err.Error(), "couldn't reach") {
		return err
	}
	return nil
}

var safeName = regexp.MustCompile(`[^a-zA-Z0-9._-]+`)

// inShow turns the file name Claude asks for into a path inside the show folder's voices folder, never outside it.
func inShow(show, name, ext string) (string, error) {
	name = strings.Trim(safeName.ReplaceAllString(filepath.Base(strings.ReplaceAll(name, `\`, "/")), "-"), "-.")
	if name == "" {
		name = fmt.Sprintf("line-%d", time.Now().UnixMilli())
	}
	if !strings.HasSuffix(strings.ToLower(name), ext) {
		name += ext
	}
	dir := filepath.Join(show, "voices")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	return filepath.Join(dir, name), nil
}

type voiceTool struct {
	Name, Description string
	Schema            map[string]any
	run               func(key, show string, in map[string]any) (string, error)
}

func str(in map[string]any, k string) string { s, _ := in[k].(string); return strings.TrimSpace(s) }

func props(required []string, p map[string]any) map[string]any {
	return map[string]any{"type": "object", "properties": p, "required": required}
}

var voiceTools = []voiceTool{
	{
		Name:        "list_voices",
		Description: "List the voices in the user's ElevenLabs account, with their voice_id, name, category and labels.",
		Schema:      props([]string{}, map[string]any{}),
		run: func(key, _ string, _ map[string]any) (string, error) {
			b, err := eleven(key, "GET", "/v1/voices", nil)
			if err != nil {
				return "", err
			}
			var r struct {
				Voices []struct {
					VoiceID     string            `json:"voice_id"`
					Name        string            `json:"name"`
					Category    string            `json:"category"`
					Description string            `json:"description"`
					Labels      map[string]string `json:"labels"`
				} `json:"voices"`
			}
			json.Unmarshal(b, &r)
			var lines []string
			for _, v := range r.Voices {
				lines = append(lines, fmt.Sprintf("%s (voice_id %s, %s) %v %s", v.Name, v.VoiceID, v.Category, v.Labels, v.Description))
			}
			if len(lines) == 0 {
				return "No voices in this account yet: design one with design_voice.", nil
			}
			return strings.Join(lines, "\n"), nil
		},
	},
	{
		Name: "design_voice",
		Description: "Design a new, original character voice from a description (age, gender, energy, pitch, accent, personality, how they talk). " +
			"Makes up to three previews, saves them as MP3s in the show folder's voices folder, and returns each preview's generated_voice_id. Save the one to use with save_voice.",
		Schema: props([]string{"character", "description"}, map[string]any{
			"character":   map[string]any{"type": "string", "description": "The character's name, used for the preview file names"},
			"description": map[string]any{"type": "string", "description": "20 to 1000 characters describing the voice"},
			"sample_text": map[string]any{"type": "string", "description": "Optional: 100 to 1000 characters the character would say, for the previews"},
		}),
		run: func(key, show string, in map[string]any) (string, error) {
			body := map[string]any{"voice_description": str(in, "description")}
			if t := str(in, "sample_text"); len(t) >= 100 {
				body["text"] = t
			} else {
				body["auto_generate_text"] = true
			}
			b, err := eleven(key, "POST", "/v1/text-to-voice/design", body)
			if err != nil {
				return "", err
			}
			var r struct {
				Previews []struct {
					ID    string `json:"generated_voice_id"`
					Audio string `json:"audio_base_64"`
				} `json:"previews"`
			}
			json.Unmarshal(b, &r)
			if len(r.Previews) == 0 {
				return "", errors.New("ElevenLabs sent no previews back")
			}
			var lines []string
			for i, p := range r.Previews {
				line := fmt.Sprintf("Preview %d: generated_voice_id %s", i+1, p.ID)
				if audio, err := base64.StdEncoding.DecodeString(p.Audio); err == nil && len(audio) > 0 {
					if f, err := inShow(show, fmt.Sprintf("%s-preview-%d", str(in, "character"), i+1), ".mp3"); err == nil && os.WriteFile(f, audio, 0o644) == nil {
						line += ", saved as " + f
					}
				}
				lines = append(lines, line)
			}
			return strings.Join(lines, "\n"), nil
		},
	},
	{
		Name:        "save_voice",
		Description: "Save a designed preview as a voice in the user's ElevenLabs account. Returns the voice_id to use with speak; write it into show.md.",
		Schema: props([]string{"generated_voice_id", "name", "description"}, map[string]any{
			"generated_voice_id": map[string]any{"type": "string"},
			"name":               map[string]any{"type": "string", "description": "e.g. the character's name and the show"},
			"description":        map[string]any{"type": "string", "description": "The description the voice was designed from"},
		}),
		run: func(key, _ string, in map[string]any) (string, error) {
			b, err := eleven(key, "POST", "/v1/text-to-voice", map[string]any{
				"voice_name": str(in, "name"), "voice_description": str(in, "description"), "generated_voice_id": str(in, "generated_voice_id")})
			if err != nil {
				return "", err
			}
			var r struct {
				VoiceID string `json:"voice_id"`
			}
			json.Unmarshal(b, &r)
			if r.VoiceID == "" {
				return "", errors.New("ElevenLabs didn't return a voice_id: " + short(string(b), 200))
			}
			return "Saved. voice_id: " + r.VoiceID, nil
		},
	},
	{
		Name: "speak",
		Description: "Record one line of dialogue in a voice and save it as an MP3 in the show folder's voices folder. Direct the delivery with audio tags in the text, " +
			"like [excited], [whispers], [laughs], [shouting], [sighs]. Returns the file and its length in seconds and in frames at 24 fps.",
		Schema: props([]string{"voice_id", "text", "file"}, map[string]any{
			"voice_id":  map[string]any{"type": "string"},
			"text":      map[string]any{"type": "string", "description": "The line, with optional audio tags"},
			"file":      map[string]any{"type": "string", "description": "File name, e.g. ep01-s03-bop-01.mp3"},
			"stability": map[string]any{"type": "number", "description": "0 (most expressive) to 1 (steadiest); 0.5 by default"},
			"model_id":  map[string]any{"type": "string", "description": "eleven_v3 by default (understands audio tags)"},
		}),
		run: func(key, show string, in map[string]any) (string, error) {
			stability, ok := in["stability"].(float64)
			if !ok {
				stability = 0.5
			}
			model := str(in, "model_id")
			if model == "" {
				model = "eleven_v3"
			}
			f, err := inShow(show, str(in, "file"), ".mp3")
			if err != nil {
				return "", err
			}
			audio, err := eleven(key, "POST", "/v1/text-to-speech/"+url.PathEscape(str(in, "voice_id"))+"?output_format=mp3_44100_128",
				map[string]any{"text": str(in, "text"), "model_id": model, "voice_settings": map[string]any{"stability": stability}})
			if err != nil {
				return "", err
			}
			if err := os.WriteFile(f, audio, 0o644); err != nil {
				return "", err
			}
			secs := float64(len(audio)) * 8 / 128000 // the MP3 is 128 kbit/s
			return fmt.Sprintf("Saved %s, about %.1f s (%d frames at 24 fps).", f, secs, int(secs*24+0.5)), nil
		},
	},
}

// serveVoices speaks MCP over stdin and stdout: one JSON-RPC message per line.
func serveVoices(in io.Reader, out io.Writer, show, dataDir string) {
	enc := json.NewEncoder(out)
	reply := func(id json.RawMessage, result any) {
		enc.Encode(map[string]any{"jsonrpc": "2.0", "id": id, "result": result})
	}
	sc := bufio.NewScanner(in)
	sc.Buffer(make([]byte, 64*1024), 16<<20)
	for sc.Scan() {
		var m struct {
			ID     json.RawMessage `json:"id"`
			Method string          `json:"method"`
			Params struct {
				ProtocolVersion string         `json:"protocolVersion"`
				Name            string         `json:"name"`
				Arguments       map[string]any `json:"arguments"`
			} `json:"params"`
		}
		if json.Unmarshal(sc.Bytes(), &m) != nil || m.ID == nil { // notifications need no answer
			continue
		}
		switch m.Method {
		case "initialize":
			v := m.Params.ProtocolVersion
			if v == "" {
				v = "2025-06-18"
			}
			reply(m.ID, map[string]any{"protocolVersion": v, "capabilities": map[string]any{"tools": map[string]any{}},
				"serverInfo": map[string]any{"name": "nebula-voices", "version": "1"}})
		case "tools/list":
			var list []map[string]any
			for _, t := range voiceTools {
				list = append(list, map[string]any{"name": t.Name, "description": t.Description, "inputSchema": t.Schema})
			}
			reply(m.ID, map[string]any{"tools": list})
		case "tools/call":
			text, err := "", errors.New("unknown tool "+m.Params.Name)
			for _, t := range voiceTools {
				if t.Name == m.Params.Name {
					if key := readKey(dataDir); key == "" {
						err = errors.New("no ElevenLabs key: the user adds it in Nebula's Settings")
					} else {
						text, err = t.run(key, show, m.Params.Arguments)
					}
				}
			}
			if err != nil {
				reply(m.ID, map[string]any{"isError": true, "content": []map[string]any{{"type": "text", "text": err.Error()}}})
			} else {
				reply(m.ID, map[string]any{"content": []map[string]any{{"type": "text", "text": text}}})
			}
		default:
			reply(m.ID, map[string]any{})
		}
	}
}

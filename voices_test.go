package main

import (
	"encoding/base64"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// fakeEleven stands in for the ElevenLabs API and records what it was asked.
func fakeEleven(t *testing.T) *[]string {
	var asked []string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		asked = append(asked, r.Method+" "+r.URL.RequestURI()+" "+string(body))
		if r.Header.Get("xi-api-key") != "good-key" {
			w.WriteHeader(401)
			io.WriteString(w, `{"detail":{"status":"invalid_api_key","message":"Invalid API key"}}`)
			return
		}
		switch r.URL.Path {
		case "/v1/user":
			io.WriteString(w, `{"subscription":{"tier":"free"}}`)
		case "/v1/voices":
			io.WriteString(w, `{"voices":[{"voice_id":"v1","name":"Narrator","category":"premade","labels":{"accent":"american"}}]}`)
		case "/v1/text-to-voice/design":
			a := base64.StdEncoding.EncodeToString([]byte("mp3-preview"))
			io.WriteString(w, `{"previews":[{"generated_voice_id":"g1","audio_base_64":"`+a+`"},{"generated_voice_id":"g2","audio_base_64":"`+a+`"}]}`)
		case "/v1/text-to-voice":
			io.WriteString(w, `{"voice_id":"v123"}`)
		case "/v1/text-to-speech/v123":
			w.Write(make([]byte, 16000)) // one second at 128 kbit/s
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(srv.Close)
	old := elevenBase
	elevenBase = srv.URL
	t.Cleanup(func() { elevenBase = old })
	return &asked
}

func callVoices(t *testing.T, show, data string, calls ...string) []map[string]any {
	var in strings.Builder
	in.WriteString(`{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}` + "\n")
	in.WriteString(`{"jsonrpc":"2.0","method":"notifications/initialized"}` + "\n")
	for i, c := range calls {
		b, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": i + 1, "method": "tools/call", "params": json.RawMessage(c)})
		in.Write(append(b, '\n'))
	}
	var out strings.Builder
	serveVoices(strings.NewReader(in.String()), &out, show, data)
	var results []map[string]any
	for _, line := range strings.Split(strings.TrimSpace(out.String()), "\n") {
		var m struct{ Result map[string]any }
		if err := json.Unmarshal([]byte(line), &m); err != nil {
			t.Fatalf("bad line %q", line)
		}
		results = append(results, m.Result)
	}
	if len(results) != len(calls)+1 { // one answer per request, none for the notification
		t.Fatalf("got %d answers for %d calls", len(results), len(calls)+1)
	}
	return results[1:]
}

func resultText(r map[string]any) string {
	c := r["content"].([]any)[0].(map[string]any)
	return c["text"].(string)
}

func TestVoiceTools(t *testing.T) {
	asked := fakeEleven(t)
	show, data := t.TempDir(), t.TempDir()
	// Without a key, every tool says how to add one.
	r := callVoices(t, show, data, `{"name":"list_voices","arguments":{}}`)
	if r[0]["isError"] != true || !strings.Contains(resultText(r[0]), "Settings") {
		t.Fatalf("no key: %v", r[0])
	}
	writeKey(data, "good-key")
	r = callVoices(t, show, data,
		`{"name":"list_voices","arguments":{}}`,
		`{"name":"design_voice","arguments":{"character":"Bop","description":"A bouncy, cheerful young cartoon hero with a bright, slightly raspy voice"}}`,
		`{"name":"save_voice","arguments":{"generated_voice_id":"g1","name":"Bop","description":"bouncy hero"}}`,
		`{"name":"speak","arguments":{"voice_id":"v123","text":"[excited] I made it!","file":"../../ep01-s02-bop-01"}}`,
		`{"name":"speak","arguments":{"voice_id":"nope","text":"hi","file":"x.mp3"}}`,
	)
	if !strings.Contains(resultText(r[0]), "Narrator (voice_id v1") {
		t.Errorf("list: %v", r[0])
	}
	if got := resultText(r[1]); !strings.Contains(got, "Preview 1: generated_voice_id g1") || !strings.Contains(got, filepath.Join(show, "voices", "Bop-preview-2.mp3")) {
		t.Errorf("design: %s", got)
	}
	if got := resultText(r[2]); got != "Saved. voice_id: v123" {
		t.Errorf("save: %s", got)
	}
	// A line lands inside the show's voices folder, whatever the file name tries.
	want := filepath.Join(show, "voices", "ep01-s02-bop-01.mp3")
	if got := resultText(r[3]); got != "Saved "+want+", about 1.0 s (24 frames at 24 fps)." {
		t.Errorf("speak: %s", got)
	}
	if _, err := os.Stat(want); err != nil {
		t.Error(err)
	}
	if r[4]["isError"] != true || !strings.Contains(resultText(r[4]), "404") {
		t.Errorf("an ElevenLabs error should come back as a tool error: %v", r[4])
	}
	all := strings.Join(*asked, "\n")
	for _, w := range []string{`"voice_description":"A bouncy`, `"auto_generate_text":true`, "/v1/text-to-speech/v123?output_format=mp3_44100_128", `"model_id":"eleven_v3"`, `"text":"[excited] I made it!"`} {
		if !strings.Contains(all, w) {
			t.Errorf("ElevenLabs wasn't asked for %s:\n%s", w, all)
		}
	}
}

func TestVoicesKeyAndAnimation(t *testing.T) {
	fakeEleven(t)
	s := newServer("127.0.0.1:1", t.TempDir())
	do := func(method, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, "/api/voices", strings.NewReader(body))
		r.Host = s.host
		r.Header.Set("X-Nebula-Token", s.token)
		w := httptest.NewRecorder()
		s.ServeHTTP(w, r)
		return w
	}
	if w := do("PUT", `{"key":"wrong"}`); w.Code != 400 || !strings.Contains(w.Body.String(), "doesn't accept that key") {
		t.Fatalf("a wrong key must be refused: %d %s", w.Code, w.Body)
	}
	if w := do("PUT", `{"key":" good-key "}`); w.Code != 200 {
		t.Fatalf("save: %d %s", w.Code, w.Body)
	}
	if w := do("GET", ""); w.Body.String() != "{\"set\":true}\n" || strings.Contains(w.Body.String(), "good-key") {
		t.Fatalf("status: %s", w.Body)
	}

	// With a key, Animation hands Claude the voice tools next to Blender.
	writeClaudeConfig(t, `{"mcpServers":{"blender":{"command":"uvx","args":["blender-mcp"]}}}`)
	show := t.TempDir()
	system, _, act, err := prepare("claude", "animation", show, s.dir)
	if err != nil || act.Allow != "mcp__blender,mcp__nebula-voices" || !strings.Contains(system, "design_voice") {
		t.Fatalf("%v %+v", err, act)
	}
	b, _ := os.ReadFile(act.MCPConfig)
	if !strings.Contains(string(b), `"args":["--voices","`+show+`","`+s.dir+`"]`) || strings.Contains(string(b), "good-key") {
		t.Fatalf("mcp config: %s", b)
	}
	do("DELETE", "")
	if w := do("GET", ""); w.Body.String() != "{\"set\":false}\n" {
		t.Fatalf("after removing: %s", w.Body)
	}
	if system, _, act, _ := prepare("claude", "animation", show, s.dir); act.Allow != "mcp__blender" || !strings.Contains(system, "Voices aren't set up") {
		t.Fatalf("without a key: %+v", act)
	}
}

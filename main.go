// Nebula: a basic AI assistant for Windows. You chat with Claude or ChatGPT through their official programs,
// signed in with your own account. Chats are saved on this PC only.
package main

import (
	"crypto/rand"
	"crypto/subtle"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

//go:embed ui/index.html
var page string

type server struct {
	host, token, dir string // dir holds chats.json and the empty folder the AI programs run in
	mu               sync.Mutex
}

func newServer(host, dir string) *server {
	b := make([]byte, 16)
	rand.Read(b)
	return &server{host: host, token: hex.EncodeToString(b), dir: dir}
}

func (s *server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	// Only this window may talk to Nebula: the Host check stops other websites reaching it through DNS tricks,
	// and the token (only in this page) stops them calling the API.
	if r.Host != s.host {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	if r.URL.Path == "/" {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:")
		io.WriteString(w, strings.Replace(page, "__TOKEN__", s.token, 1))
		return
	}
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Nebula-Token")), []byte(s.token)) != 1 {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	switch {
	case r.URL.Path == "/api/agents" && r.Method == http.MethodGet:
		var list []agentStatus
		for _, id := range []string{"claude", "codex"} {
			list = append(list, agents[id].status(r.Context()))
		}
		json.NewEncoder(w).Encode(list)
	case r.URL.Path == "/api/spaces" && r.Method == http.MethodGet:
		// For Roblox Studio and Animation: what's missing before Nebula can work there ("" when it's set up).
		setup := map[string]string{}
		for id, sp := range spaces {
			if sp.MCP != nil {
				if _, _, ok := findMCP(sp.MCP); !ok {
					setup[id] = sp.Setup
				} else {
					setup[id] = ""
				}
			}
		}
		json.NewEncoder(w).Encode(setup)
	case r.URL.Path == "/api/voices":
		s.voicesKey(w, r)
	case r.URL.Path == "/api/chats" && r.Method == http.MethodGet:
		b, err := os.ReadFile(filepath.Join(s.dir, "chats.json"))
		if err != nil {
			b = []byte("[]")
		}
		w.Write(b)
	case r.URL.Path == "/api/chats" && r.Method == http.MethodPut:
		s.saveChats(w, r)
	case r.URL.Path == "/api/chat" && r.Method == http.MethodPost:
		s.chat(w, r)
	default:
		http.NotFound(w, r)
	}
}

// voicesKey says whether an ElevenLabs key is saved (never the key itself), saves a new one after checking it, or removes it.
func (s *server) voicesKey(w http.ResponseWriter, r *http.Request) {
	switch r.Method {
	case http.MethodGet:
		json.NewEncoder(w).Encode(map[string]bool{"set": readKey(s.dir) != ""})
	case http.MethodPut:
		var req struct{ Key string }
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096)).Decode(&req) != nil || strings.TrimSpace(req.Key) == "" {
			http.Error(w, "Paste your ElevenLabs API key first.", http.StatusBadRequest)
			return
		}
		key := strings.TrimSpace(req.Key)
		if err := checkKey(key); err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		if err := writeKey(s.dir, key); err != nil {
			http.Error(w, err.Error(), http.StatusInternalServerError)
		}
	case http.MethodDelete:
		os.Remove(filepath.Join(s.dir, "secrets.json"))
	default:
		http.NotFound(w, r)
	}
}

// saveChats replaces chats.json, through a temporary file so a crash mid-write can't lose the old one.
func (s *server) saveChats(w http.ResponseWriter, r *http.Request) {
	b, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 64<<20))
	if err != nil || !json.Valid(b) {
		http.Error(w, "bad chats", http.StatusBadRequest)
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	tmp := filepath.Join(s.dir, "chats.json.tmp")
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	if err := os.Rename(tmp, filepath.Join(s.dir, "chats.json")); err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
	}
}

// chat streams one reply as lines of JSON. Closing the request (the Stop button) ends the AI program.
func (s *server) chat(w http.ResponseWriter, r *http.Request) {
	var req struct{ Agent, Session, Mode, Folder, Prompt string }
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&req) != nil || strings.TrimSpace(req.Prompt) == "" {
		http.Error(w, "bad request", http.StatusBadRequest)
		return
	}
	a, ok := agents[req.Agent]
	if _, known := modes[req.Mode]; !ok || !known {
		http.Error(w, "unknown agent or mode", http.StatusBadRequest)
		return
	}
	os.MkdirAll(filepath.Join(s.dir, "work"), 0o700)
	w.Header().Set("Content-Type", "application/x-ndjson")
	flush := func() {}
	if f, ok := w.(http.Flusher); ok {
		flush = f.Flush
	}
	enc := json.NewEncoder(w)
	send := func(e event) {
		enc.Encode(e)
		flush()
	}
	system, dir, act, err := prepare(a.ID, req.Mode, req.Folder, s.dir)
	if err != nil {
		send(event{Error: err.Error()})
		return
	}
	a.run(r.Context(), dir, req.Session, system, req.Prompt, act, send)
}

func main() {
	if len(os.Args) == 4 && os.Args[1] == "--voices" { // started by Claude Code as the voice tool
		serveVoices(os.Stdin, os.Stdout, os.Args[2], os.Args[3])
		return
	}
	config, _ := os.UserConfigDir()
	dir := filepath.Join(config, "Nebula")
	os.MkdirAll(dir, 0o700)
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fail("Nebula couldn't start: " + err.Error())
		return
	}
	s := newServer(ln.Addr().String(), dir)
	go http.Serve(ln, s)
	openWindow("http://"+s.host+"/", dir)
}

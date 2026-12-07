package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// fakeProgram puts a stand-in for claude or codex on PATH: a shell script with the given body.
func fakeProgram(t *testing.T, name, body string) {
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, name), []byte("#!/bin/sh\n"+body), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", dir+string(os.PathListSeparator)+os.Getenv("PATH"))
}

func collect(a agent, ctx context.Context, session, prompt string) (text, sess, errs string) {
	return collectMode(a, ctx, session, "", prompt)
}

func collectMode(a agent, ctx context.Context, session, mode, prompt string) (text, sess, errs string) {
	a.run(ctx, os.TempDir(), session, chatSystem(mode), prompt, action{}, func(e event) {
		text += e.Text
		sess += e.Session
		errs += e.Error
	})
	return
}

// The lines below are trimmed from a real `claude -p --output-format stream-json --include-partial-messages` run.
const claudeStream = `{"type":"system","subtype":"hook_started","session_id":"s1"}
{"type":"system","subtype":"init","cwd":"/x","session_id":"s1","tools":[]}
{"type":"stream_event","event":{"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":""}},"session_id":"s1"}
{"type":"stream_event","event":{"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"Hello there"}},"session_id":"s1"}
{"type":"stream_event","event":{"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":", friend!"}},"session_id":"s1"}
{"type":"assistant","message":{"content":[{"type":"text","text":"Hello there, friend!"}]}}
{"type":"result","subtype":"success","is_error":false,"result":"Hello there, friend!","session_id":"s1"}`

func TestClaudeStreamsTextAndSession(t *testing.T) {
	// The script records its arguments and stdin, so the test can check how Claude was started.
	log := filepath.Join(t.TempDir(), "args")
	fakeProgram(t, "claude", `echo "$@" > `+log+`; cat >> `+log+`; cat <<'EOF'
`+claudeStream+`
EOF
`)
	text, sess, errs := collectMode(agents["claude"], context.Background(), "old-session", "roblox", "What's 2 + 2? \"quotes\" & pipes |")
	if text != "Hello there, friend!" || sess != "s1" || errs != "" {
		t.Fatalf("text %q session %q errors %q", text, sess, errs)
	}
	got, _ := os.ReadFile(log)
	for _, want := range []string{"--tools  --strict-mcp-config", "--setting-sources project", "--resume old-session", "Write Luau for current Roblox APIs", `What's 2 + 2? "quotes" & pipes |`} {
		if !strings.Contains(string(got), want) {
			t.Errorf("claude was started without %q:\n%s", want, got)
		}
	}
}

func TestClaudeErrors(t *testing.T) {
	fakeProgram(t, "claude", `cat > /dev/null; echo '{"type":"result","subtype":"success","is_error":true,"result":"Not logged in · Please run /login"}'; exit 1`)
	if _, _, errs := collect(agents["claude"], context.Background(), "", "hi"); errs != "Not logged in · Please run /login" {
		t.Fatalf("errors %q", errs)
	}
	// A crash with no result line reports what it printed to stderr.
	fakeProgram(t, "claude", `cat > /dev/null; echo 'something broke' >&2; exit 3`)
	if _, _, errs := collect(agents["claude"], context.Background(), "", "hi"); !strings.Contains(errs, "something broke") {
		t.Fatalf("errors %q", errs)
	}
}

func TestCodexEvents(t *testing.T) {
	log := filepath.Join(t.TempDir(), "args")
	fakeProgram(t, "codex", `echo "$@" > `+log+`; cat > /dev/null; cat <<'EOF'
{"type":"thread.started","thread_id":"t9"}
{"type":"turn.started"}
{"type":"item.completed","item":{"id":"i0","type":"reasoning","text":"thinking"}}
{"type":"item.completed","item":{"id":"i1","type":"agent_message","text":"Four."}}
{"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":2}}
EOF
`)
	text, sess, errs := collect(agents["codex"], context.Background(), "t8", "2+2?")
	if text != "Four." || sess != "t9" || errs != "" {
		t.Fatalf("text %q session %q errors %q", text, sess, errs)
	}
	got, _ := os.ReadFile(log)
	if !strings.Contains(string(got), "--sandbox read-only --ignore-user-config resume t8 -") {
		t.Fatalf("codex args: %s", got)
	}
	// A new Codex chat gets Nebula's instructions at the start of the first message.
	fakeProgram(t, "codex", `cat > `+log+`; echo '{"type":"thread.started","thread_id":"t1"}'`)
	collectMode(agents["codex"], context.Background(), "", "study", "hi")
	if got, _ := os.ReadFile(log); !strings.HasPrefix(string(got), systemPrompt) || !strings.Contains(string(got), "The user is studying") || !strings.HasSuffix(string(got), "\n\nhi") {
		t.Fatalf("codex prompt: %q", got)
	}
	fakeProgram(t, "codex", `cat > /dev/null; echo '{"type":"turn.failed","error":{"message":"usage limit reached"}}'`)
	if _, _, errs := collect(agents["codex"], context.Background(), "", "hi"); errs != "usage limit reached" {
		t.Fatalf("errors %q", errs)
	}
}

func TestStopEndsTheProgram(t *testing.T) {
	fakeProgram(t, "claude", `cat > /dev/null; sleep 30`)
	ctx, cancel := context.WithTimeout(context.Background(), 300*time.Millisecond)
	defer cancel()
	start := time.Now()
	if _, _, errs := collect(agents["claude"], ctx, "", "hi"); errs != "" {
		t.Fatalf("stopping isn't an error, got %q", errs)
	}
	if time.Since(start) > 10*time.Second {
		t.Fatal("the program kept running after Stop")
	}
}

func TestMissingProgram(t *testing.T) {
	t.Setenv("PATH", t.TempDir())
	t.Setenv("HOME", t.TempDir())
	if _, _, errs := collect(agents["claude"], context.Background(), "", "hi"); !strings.Contains(errs, "isn't set up on this PC") {
		t.Fatalf("errors %q", errs)
	}
}

func TestServerGuardsAndSavesChats(t *testing.T) {
	s := newServer("127.0.0.1:1234", t.TempDir())
	do := func(method, path, host, token, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Host = host
		if token != "" {
			r.Header.Set("X-Nebula-Token", token)
		}
		w := httptest.NewRecorder()
		s.ServeHTTP(w, r)
		return w
	}
	if w := do("GET", "/", "evil.example:1234", "", ""); w.Code != http.StatusForbidden {
		t.Fatalf("other hosts must be refused, got %d", w.Code)
	}
	if w := do("GET", "/", s.host, "", ""); !strings.Contains(w.Body.String(), s.token) || strings.Contains(w.Body.String(), "__TOKEN__") {
		t.Fatal("the page must carry the token")
	}
	if w := do("GET", "/api/chats", s.host, "wrong", ""); w.Code != http.StatusForbidden {
		t.Fatalf("a wrong token must be refused, got %d", w.Code)
	}
	if w := do("GET", "/api/chats", s.host, s.token, ""); w.Body.String() != "[]" {
		t.Fatalf("no chats yet should be [], got %q", w.Body.String())
	}
	if w := do("PUT", "/api/chats", s.host, s.token, "not json"); w.Code != http.StatusBadRequest {
		t.Fatalf("bad JSON must not replace the chats, got %d", w.Code)
	}
	do("PUT", "/api/chats", s.host, s.token, `[{"id":"a","title":"Hi"}]`)
	if w := do("GET", "/api/chats", s.host, s.token, ""); w.Body.String() != `[{"id":"a","title":"Hi"}]` {
		t.Fatalf("chats didn't round-trip: %q", w.Body.String())
	}

	if w := do("POST", "/api/chat", s.host, s.token, `{"agent":"claude","mode":"hacker","prompt":"hi"}`); w.Code != http.StatusBadRequest {
		t.Fatalf("an unknown mode must be refused, got %d", w.Code)
	}
	fakeProgram(t, "claude", "cat > /dev/null; cat <<'EOF'\n"+claudeStream+"\nEOF\n")
	w := do("POST", "/api/chat", s.host, s.token, `{"agent":"claude","prompt":"hi"}`)
	if got := w.Body.String(); got != "{\"session\":\"s1\"}\n{\"text\":\"Hello there\"}\n{\"text\":\", friend!\"}\n" {
		t.Fatalf("stream: %q", got)
	}
}

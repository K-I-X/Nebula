"""Self-check without a screen or API: python test_nebula.py"""
import os, sys, tempfile, types
from unittest import mock

fake = types.ModuleType("pyautogui")
fake.click = mock.Mock()
sys.modules["pyautogui"] = fake
import nebula

# every tool produces a valid schema Claude can read
for t in nebula.TOOLS:
    d = t.to_dict()
    assert d["name"] and d["input_schema"]["type"] == "object", d

# clicks are scaled from screenshot pixels back to real screen pixels (2560-wide screen -> 2x)
nebula.scale = 2560 / nebula.SHOT_WIDTH
nebula.click.call({"x": 100, "y": 50})
fake.click.assert_called_with(200, 100, clicks=1, button="left")

# themes swap every color, and each theme defines all of them
for name, colors in nebula.THEMES.items():
    assert len(colors) == len(nebula.THEME_KEYS), name
    nebula.apply_theme(name)
    assert nebula.ACC == colors[nebula.THEME_KEYS.index("ACC")]
nebula.apply_theme("nebula")

# memory survives a round trip and shows up in the system prompt
with tempfile.TemporaryDirectory() as d:
    nebula.MEMORY = os.path.join(d, "memory.json")
    nebula.remember.call({"fact": "The user's name is Sam"})
    nebula.remember.call({"fact": "Prefers Celsius"})
    assert "The user's name is Sam" in nebula.system_prompt()
    nebula.forget.call({"text": "celsius"})
    assert nebula.load_memory() == ["The user's name is Sam"]

# YouTube links in their usual shapes all give the video id
for link in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42", "https://youtu.be/dQw4w9WgXcQ",
             "https://youtube.com/shorts/dQw4w9WgXcQ", "youtube.com/embed/dQw4w9WgXcQ?si=x"):
    assert nebula.YOUTUBE_ID.search(link).group(1) == "dQw4w9WgXcQ", link
assert nebula.YOUTUBE_ID.search("https://example.com/video") is None

# picking a model from an account's model list: newest general model, skipping mini/audio/lite variants
M = lambda i, created=0: types.SimpleNamespace(id=i, created=created)
assert nebula.pick_model("chatgpt", [M("gpt-4o", 1), M("gpt-6.1-terra", 9), M("gpt-6.1-terra-mini", 10),
                                     M("gpt-6.1-terra-2026-10-26", 9), M("gpt-realtime", 11), M("dall-e-3", 12)]) == "gpt-6.1-terra"
assert nebula.pick_model("gemini", [M("models/gemini-2.5-flash"), M("models/gemini-3.8-flash"),
                                    M("models/gemini-3.8-flash-lite"), M("models/gemini-3.8-pro"),
                                    M("models/gemini-3.10-flash-preview")]) == "gemini-3.10-flash-preview"
try:
    nebula.pick_model("gemini", [M("models/text-embedding-004")])
    raise AssertionError("expected no model")
except ValueError:
    pass

# the ChatGPT/Gemini tool loop: a tool call (a screenshot), then a reply
def reply(content=None, calls=None):
    from openai.types.chat import ChatCompletionMessage
    msg = ChatCompletionMessage.model_validate({"role": "assistant", "content": content, "tool_calls": calls})
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])
replies = [reply(calls=[{"id": "c1", "type": "function", "function": {"name": "take_screenshot", "arguments": "{}"}}]),
           reply("I see your desktop, sir.")]
sent = []
fake_client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(
    create=lambda **kw: (sent.append(kw), replies.pop(0))[1])))
nebula.client, nebula.provider, nebula.model = fake_client, "chatgpt", "gpt-test"
nebula.history.clear()
fake.screenshot = lambda: __import__("PIL.Image", fromlist=["Image"]).new("RGB", (2560, 1440))
assert nebula.ask("What's on my screen?") == "I see your desktop, sir."
roles = [m["role"] for m in nebula.history]
assert roles == ["user", "assistant", "tool", "user", "assistant"], roles
assert nebula.history[3]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
assert sent[0]["messages"][0]["role"] == "system" and "web_search" in sent[0]["messages"][0]["content"]
assert all("parameters" not in t["function"] or "title" not in str(t["function"]["parameters"]) for t in sent[0]["tools"])
nebula.provider = "claude"

# phone: contacts, numbers, and the exact requests sent to Twilio (no real calls)
import json as _json, urllib.parse as _up
with tempfile.TemporaryDirectory() as d:
    nebula.CONTACTS, nebula.CONFIG = os.path.join(d, "contacts.json"), os.path.join(d, "config.json")
    nebula.OLD_CONFIG = os.path.join(d, "none.json")
    nebula.save_contact.call({"name": "Mum", "number": "+44 7700 900123"})
    assert nebula.resolve_number("mum") == "+447700900123"
    assert nebula.resolve_number("+1 (415) 555-0123") == "+14155550123"
    for bad in ("Dave", "07700 900123"):  # unknown contact; number without country code
        try:
            nebula.resolve_number(bad)
            raise AssertionError(bad)
        except ValueError:
            pass

    requests = []
    def fake_urlopen(req, timeout=None):
        requests.append((req.full_url, _up.parse_qs((req.data or b"").decode())))
        body = {"sid": "CA123"} if req.full_url.endswith("Calls.json") else {"messages": [
            {"sid": "SM1", "from": "+447700900123", "body": "hi", "direction": "inbound"},
            {"sid": "SM2", "from": "+15550100", "body": "sent by us", "direction": "outbound-api"}]}
        return mock.MagicMock(__enter__=lambda s: mock.Mock(read=lambda: _json.dumps(body).encode()))
    nebula.save_config(twilio_sid="ACx", twilio_token="t", twilio_number="+15550100", my_phone="+15550199")
    with mock.patch("urllib.request.urlopen", fake_urlopen):
        assert "Calling +447700900123" in nebula.call_phone.call({"who": "Mum", "message": "Late <10 min> & sorry"})
        url, form = requests[-1]
        assert url.endswith("/Accounts/ACx/Calls.json") and form["To"] == ["+447700900123"] and form["From"] == ["+15550100"]
        assert "Late &lt;10 min&gt; &amp; sorry" in form["Twiml"][0] and "Polly.Brian" in form["Twiml"][0]
        nebula.call_phone.call({"who": "Mum"})  # connect: rings my phone, then dials Mum
        url, form = requests[-1]
        assert form["To"] == ["+15550199"] and "<Dial" in form["Twiml"][0] and "+447700900123" in form["Twiml"][0]
        assert nebula.read_texts.call({}) == "Mum: hi"
        assert nebula.hang_up.call({}) == "Call ended" and requests[-1][0].endswith("Calls/CA123.json")

# commands never run without approval (no window here, so confirm() says no)
assert "declined" in nebula.run_command.call({"command": "Remove-Item C:\\\\important"})
print("ok")

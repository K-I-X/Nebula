"""NEBULA - Neural Executive Butler for Unified Local Automation.
A voice + chat desktop assistant for Windows, powered by Claude.
"""
import asyncio
import base64
import ctypes
import calendar
import io
import json
import math
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import tempfile
import threading
import tkinter as tk
import webbrowser
import xml.etree.ElementTree as ET
from tkinter import messagebox, simpledialog
from xml.sax.saxutils import escape as xml_escape

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import anthropic
import openai
import pyautogui
from anthropic import beta_tool
import psutil
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageTk

VOICE = "en-GB-RyanNeural"  # calm British male voice from Microsoft Edge TTS
VERSION = "0.5"
MODEL = "claude-opus-5-5"
SHOT_WIDTH = 1280  # screenshots are shrunk to this width before sending to Claude

SYSTEM = """You are NEBULA (Neural Executive Butler for Unified Local Automation), a calm, witty,
impeccably polite British AI assistant running on the user's Windows PC. Address the user as "sir".

Your replies are spoken aloud: keep them to one or two short sentences unless you are reporting data,
with no markdown, lists or emoji. Reply in the language the user spoke, but write tool inputs in English.
Don't announce what you are about to do; call the tool, then report the result briefly. Call each tool
once and never repeat an action that already worked. Make a sensible assumption rather than asking.

Choosing tools:
- Volume, media keys, brightness, lock, show desktop: system_control.
- Playing a song or video: play_youtube. Opening apps, sites, files or folders: open_item.
- Facts, news, prices, weather or anything current: web_search.
- Anything else on screen: take a screenshot first, then click or type using coordinates from the most
  recent screenshot, and take another screenshot to check the result.
- Files, folders, settings or system info that need a command: run_command (PowerShell; the user
  approves every command).
- When the user tells you something worth keeping (name, preferences, people, routines), save it with
  remember. Use forget when they ask you to.
- Phone: you have your own phone number. call_phone with a message calls and speaks it for the user; without
  a message it connects the user to the person. send_text and read_texts handle texts; save_contact stores
  numbers so the user can use names.
Ask before anything destructive (deleting files, sending messages or emails, purchases)."""

try:  # use real pixel coordinates on scaled (high-DPI) displays, or clicks land in the wrong place
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

scale = 1.0  # real screen pixels per screenshot pixel, set by take_screenshot

APPDATA = os.environ.get("APPDATA", os.path.expanduser("~"))
CONFIG = os.path.join(APPDATA, "NEBULA", "config.json")
OLD_CONFIG = os.path.join(APPDATA, "ORION", "config.json")  # carried over from the ORION builds
MEMORY = os.path.join(APPDATA, "NEBULA", "memory.json")
CONTACTS = os.path.join(APPDATA, "NEBULA", "contacts.json")
ui = None  # the running App, so tools can reach the window (themes, reminders, confirmations)


def load_config():
    for path in (CONFIG, OLD_CONFIG):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return {}


def save_config(**changes):
    cfg = {**load_config(), **changes}
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w") as f:
        json.dump(cfg, f)


def load_memory():
    try:
        with open(MEMORY, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save_memory(facts):
    os.makedirs(os.path.dirname(MEMORY), exist_ok=True)
    with open(MEMORY, "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=1)


# ---------- NEBULA's own phone number (Twilio) ----------

TWILIO_VOICE = "Polly.Brian"  # British male voice for what NEBULA says on calls
last_call = None  # sid of the call NEBULA placed most recently, for hang_up


def load_contacts():
    try:
        with open(CONTACTS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_contacts(contacts):
    os.makedirs(os.path.dirname(CONTACTS), exist_ok=True)
    with open(CONTACTS, "w", encoding="utf-8") as f:
        json.dump(contacts, f, ensure_ascii=False, indent=1)


def resolve_number(who):
    """A saved contact's number, or a typed number in international format."""
    who = (who or "").strip()
    contacts = load_contacts()
    for name, number in contacts.items():
        if name.lower() == who.lower():
            return number
    digits = re.sub(r"[^\d+]", "", who)
    if len(digits.lstrip("+")) >= 6:
        if not digits.startswith("+"):
            raise ValueError(f"Add the country code to {who}, like +44 or +1")
        return digits
    raise ValueError(f"No contact called {who}. Save them first or give the number")


def twilio(path, data=None, sid=None, token=None):
    """Call the Twilio REST API; returns the JSON reply. Raises RuntimeError with Twilio's own message."""
    cfg = load_config()
    sid, token = sid or cfg.get("twilio_sid"), token or cfg.get("twilio_token")
    if not (sid and token):
        raise RuntimeError("NEBULA doesn't have a phone number yet. Set it up in the CALL tab")
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/{path}",
        data=urllib.parse.urlencode(data).encode() if data else None,
        headers={"Authorization": "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("message")
        except ValueError:
            msg = None
        raise RuntimeError("Twilio rejected the Account SID or Auth Token" if e.code == 401 else
                           msg or f"Twilio error {e.code}") from None


def say_twiml(text):
    return f'<Say voice="{TWILIO_VOICE}">{xml_escape(text)}</Say>'


def place_call(who, message=""):
    """With a message: NEBULA calls and speaks it. Without: rings your mobile, then connects you."""
    global last_call
    cfg = load_config()
    number, mine = cfg.get("twilio_number"), cfg.get("my_phone")
    target = resolve_number(who)
    if message:
        twiml = f"<Response><Pause length=\"1\"/>{say_twiml(message)}<Pause length=\"1\"/>{say_twiml(message)}</Response>"
        to = target
    else:
        if not mine:
            raise RuntimeError("Add your own mobile number in the CALL tab so NEBULA can connect you")
        twiml = (f"<Response>{say_twiml('Connecting your call, sir.')}"
                 f'<Dial callerId="{xml_escape(number)}">{xml_escape(target)}</Dial></Response>')
        to = mine
    call = twilio("Calls.json", {"To": to, "From": number, "Twiml": twiml})
    last_call = call.get("sid")
    return target


def recent_texts(limit=10):
    """Texts people sent to NEBULA's number, newest first: [(sid, from, body)]."""
    number = load_config().get("twilio_number")
    page = twilio("Messages.json?" + urllib.parse.urlencode({"To": number, "PageSize": limit}))
    return [(m["sid"], m["from"], m["body"]) for m in page.get("messages", []) if m.get("direction") == "inbound"]


YOUTUBE_ID = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([\w-]{11})")


def confirm(question):
    """Ask the user yes/no in a dialog from a worker thread; False if there is no window."""
    if not ui:
        return False
    done, answer = threading.Event(), []

    def show():
        answer.append(messagebox.askyesno("NEBULA", question, parent=ui.root))
        done.set()
    ui.root.after(0, show)
    done.wait()
    return answer[0]


# ---------- tools Claude can call ----------

@beta_tool
def take_screenshot():
    """Capture the whole screen. Coordinates for click() refer to this image."""
    global scale
    img = pyautogui.screenshot()
    scale = img.width / SHOT_WIDTH
    img = img.resize((SHOT_WIDTH, round(img.height / scale))).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    data = base64.standard_b64encode(buf.getvalue()).decode()
    return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}]


@beta_tool
def click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    """Click on the screen.

    Args:
        x: X coordinate in the latest screenshot.
        y: Y coordinate in the latest screenshot.
        button: "left", "right" or "middle".
        double: True for a double-click.
    """
    pyautogui.click(round(x * scale), round(y * scale), clicks=2 if double else 1, button=button)
    return "clicked"


@beta_tool
def type_text(text: str) -> str:
    """Type text at the current cursor position.

    Args:
        text: The text to type.
    """
    pyautogui.write(text, interval=0.01)
    return "typed"


@beta_tool
def press_keys(keys: str) -> str:
    """Press a key or key combination.

    Args:
        keys: Keys joined by "+", e.g. "enter", "ctrl+c", "alt+tab", "win+d".
    """
    pyautogui.hotkey(*keys.lower().split("+"))
    return "pressed"


@beta_tool
def scroll(amount: int) -> str:
    """Scroll the mouse wheel at the current pointer position.

    Args:
        amount: Positive scrolls up, negative scrolls down (about 120 per notch).
    """
    pyautogui.scroll(amount)
    return "scrolled"


@beta_tool
def open_item(target: str) -> str:
    """Open an app, website, file or folder.

    Args:
        target: A URL (https://...), a file/folder path, or an app name like "notepad" or "spotify".
    """
    try:
        os.startfile(target)
    except OSError:  # not a path/URL/registered app: search for it in the Start menu
        pyautogui.press("win")
        pyautogui.sleep(0.8)
        pyautogui.write(target, interval=0.02)
        pyautogui.sleep(0.8)
        pyautogui.press("enter")
    return f"opened {target}"


@beta_tool
def call_phone(who: str, message: str = "") -> str:
    """Phone someone from NEBULA's own number.

    Args:
        who: A saved contact's name, or a number with country code, e.g. "+14155550123".
        message: If given, NEBULA calls and speaks this message itself (then hangs up). If empty, NEBULA rings
            the user's own mobile and connects them to the person so they can talk.
    """
    if not load_config().get("twilio_number"):  # no number of its own yet: dial through Phone Link instead
        os.startfile("tel:" + resolve_number(who))
        return "NEBULA has no phone number yet, so Phone Link opened with the number; the user presses Call there."
    target = place_call(who, message)
    return f"Calling {target}" + (" to deliver the message" if message else "; the user's phone rings first")


@beta_tool
def send_text(who: str, message: str) -> str:
    """Send a text message (SMS) from NEBULA's own number.

    Args:
        who: A saved contact's name, or a number with country code.
        message: The text to send.
    """
    cfg = load_config()
    if not cfg.get("twilio_number"):
        raise RuntimeError("NEBULA doesn't have a phone number yet. Set it up in the CALL tab")
    to = resolve_number(who)
    twilio("Messages.json", {"To": to, "From": cfg["twilio_number"], "Body": message})
    return f"Text sent to {to}"


@beta_tool
def read_texts(limit: int = 5) -> str:
    """Read the latest texts people sent to NEBULA's number.

    Args:
        limit: How many to read.
    """
    names = {v: k for k, v in load_contacts().items()}
    texts = recent_texts(max(1, min(limit, 20)))
    return "\n".join(f"{names.get(frm, frm)}: {body}" for _, frm, body in texts) or "No texts yet"


@beta_tool
def hang_up() -> str:
    """End the call NEBULA placed most recently."""
    if not last_call:
        return "There is no call to end"
    twilio(f"Calls/{last_call}.json", {"Status": "completed"})
    return "Call ended"


@beta_tool
def save_contact(name: str, number: str) -> str:
    """Save (or update) a contact so the user can call or text them by name.

    Args:
        name: The contact's name, e.g. "Mum".
        number: Their number with country code, e.g. "+447700900123".
    """
    contacts = load_contacts()
    contacts[name.strip()] = resolve_number(number)
    save_contacts(contacts)
    if ui:
        ui.root.after(0, ui.refresh_contacts)
    return f"Saved {name}"


@beta_tool
def system_control(action: str, amount: int = 1) -> str:
    """Control the PC: volume, media playback, brightness, lock or show the desktop.

    Args:
        action: One of volume_up, volume_down, mute, play_pause, next_track, previous_track,
            brightness, lock, show_desktop.
        amount: Steps for volume (each about 2%), or 0-100 for brightness.
    """
    keys = {"volume_up": "volumeup", "volume_down": "volumedown", "mute": "volumemute",
            "play_pause": "playpause", "next_track": "nexttrack", "previous_track": "prevtrack"}
    if action in keys:
        pyautogui.press(keys[action], presses=max(1, min(amount, 50)) if action.startswith("volume_") else 1)
    elif action == "brightness":
        level = max(0, min(amount, 100))
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods)"
                        f".WmiSetBrightness(1,{level})"], check=True, capture_output=True, timeout=15)
    elif action == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif action == "show_desktop":
        pyautogui.hotkey("win", "d")
    else:
        raise ValueError(f"unknown action {action}")
    return "done"


@beta_tool
def play_youtube(query: str) -> str:
    """Play the top YouTube result for a search, e.g. a song or video name.

    Args:
        query: What to search for on YouTube.
    """
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            found = re.search(r'"videoId":"([\w-]{11})"', r.read().decode("utf-8", "ignore"))
    except OSError:
        found = None
    if found:
        url = "https://www.youtube.com/watch?v=" + found.group(1)
    webbrowser.open(url)
    if found and ui:
        ui.root.after(0, ui.set_video, url)
    return f"Playing {url}" if found else f"Opened YouTube search results for {query}"


@beta_tool
def set_reminder(minutes: float, message: str) -> str:
    """Remind the user after a delay: NEBULA speaks the message and brings its window forward.

    Args:
        minutes: How many minutes from now.
        message: What to remind the user about.
    """
    # shortcut: reminders live in memory only and are lost if NEBULA closes; persist them if needed
    threading.Timer(max(0.0, minutes) * 60, lambda: ui and ui.remind(message)).start()
    return f"Reminder set for {minutes:g} minutes from now"


@beta_tool
def run_command(command: str) -> str:
    """Run a PowerShell command on the PC and return its output. The user approves every command first.

    Args:
        command: The PowerShell command to run.
    """
    if not confirm(f"NEBULA wants to run this PowerShell command:\n\n{command}\n\nAllow it?"):
        return "The user declined to run this command."
    r = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True,
                       timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = (r.stdout + r.stderr).strip() or f"(no output, exit code {r.returncode})"
    return out[-4000:]


@beta_tool
def remember(fact: str) -> str:
    """Save a fact about the user to long-term memory, kept between sessions.

    Args:
        fact: A short fact, e.g. "The user's name is Sam" or "Prefers Celsius".
    """
    facts = load_memory()
    if fact not in facts:
        save_memory(facts + [fact])
    return "Saved to memory"


@beta_tool
def forget(text: str) -> str:
    """Remove memories that contain this text.

    Args:
        text: Words that appear in the memories to remove.
    """
    facts = load_memory()
    kept = [f for f in facts if text.lower() not in f.lower()]
    save_memory(kept)
    return f"Forgot {len(facts) - len(kept)} item(s)"


@beta_tool
def set_theme(name: str) -> str:
    """Change NEBULA's color theme.

    Args:
        name: One of nebula, arc, crimson, emerald, gold.
    """
    name = name.lower()
    if name not in THEMES:
        raise ValueError(f"unknown theme {name}; choose from {', '.join(THEMES)}")
    if ui:
        ui.root.after(0, ui.set_theme, name)
    return f"Theme set to {name}"


TOOLS = [take_screenshot, click, type_text, press_keys, scroll, open_item, call_phone, send_text, read_texts,
         hang_up, save_contact, system_control, play_youtube, set_reminder, run_command, remember, forget, set_theme]
BY_NAME = {t.name: t for t in TOOLS}

# plain-English lines shown in the chat while NEBULA works
DESCRIBE = {
    "take_screenshot": lambda a: "Looking at the screen",
    "click": lambda a: f"Clicking at {a.get('x')}, {a.get('y')}",
    "type_text": lambda a: f"Typing \u201c{a.get('text', '')[:40]}\u201d",
    "press_keys": lambda a: f"Pressing {a.get('keys')}",
    "scroll": lambda a: "Scrolling",
    "open_item": lambda a: f"Opening {a.get('target')}",
    "call_phone": lambda a: f"Calling {a.get('who')}" + (f": \u201c{a['message'][:40]}\u201d" if a.get("message") else ""),
    "send_text": lambda a: f"Texting {a.get('who')}: \u201c{a.get('message', '')[:40]}\u201d",
    "read_texts": lambda a: "Reading texts",
    "hang_up": lambda a: "Hanging up",
    "save_contact": lambda a: f"Saving contact {a.get('name')}",
    "system_control": lambda a: f"{a.get('action', '').replace('_', ' ').capitalize()}",
    "play_youtube": lambda a: f"Playing {a.get('query')} on YouTube",
    "set_reminder": lambda a: f"Reminder in {a.get('minutes')} min: {a.get('message')}",
    "run_command": lambda a: f"PowerShell: {a.get('command', '')[:60]}",
    "remember": lambda a: f"Remembering: {a.get('fact')}",
    "forget": lambda a: f"Forgetting: {a.get('text')}",
    "set_theme": lambda a: f"Switching to the {a.get('name')} theme",
}


# ---------- brain ----------

# Three AI services NEBULA can run on: (name shown, where to get a key, OpenAI-compatible base URL)
PROVIDERS = {
    "claude": ("CLAUDE", "https://console.anthropic.com/settings/keys", None),
    "chatgpt": ("CHATGPT", "https://platform.openai.com/api-keys", None),
    "gemini": ("GEMINI", "https://aistudio.google.com/apikey", "https://generativelanguage.googleapis.com/v1beta/openai/"),
}
KEY_FIELD = {"claude": "api_key", "chatgpt": "openai_key", "gemini": "gemini_key"}  # config.json names
AUTH_ERRORS = (anthropic.AuthenticationError, openai.AuthenticationError)
CONNECTION_ERRORS = (anthropic.APIConnectionError, openai.APIConnectionError)
STATUS_ERRORS = (anthropic.APIStatusError, openai.APIStatusError)

client = None
provider, model = "claude", MODEL
history = []  # shortcut: keeps every screenshot forever; restart the app if long chats get slow/costly


def saved_ai():
    """(provider, key, model) from config, falling back to an ANTHROPIC_API_KEY in the environment."""
    cfg = load_config()
    prov = cfg.get("provider", "claude")
    key = cfg.get(KEY_FIELD.get(prov, "api_key")) or (os.environ.get("ANTHROPIC_API_KEY") if prov == "claude" else None)
    return prov, key, cfg.get("model_" + prov, MODEL if prov == "claude" else None)


def make_client(prov, key):
    if prov == "claude":
        return anthropic.Anthropic(api_key=key)
    return openai.OpenAI(api_key=key, base_url=PROVIDERS[prov][2])


def pick_model(prov, models):
    """Newest general chat model from a models.list() result, so no model name is hard-coded."""
    if prov == "chatgpt":
        skip = ("mini", "nano", "audio", "realtime", "transcribe", "tts", "image", "search", "codex", "instruct",
                "oss", "preview", "deep-research", "chat-latest")
        ok = [m for m in models if m.id.startswith("gpt-") and not any(w in m.id for w in skip)]
        # newest first; among equals prefer the plain alias over a dated snapshot like gpt-x-2026-01-01
        ok.sort(key=lambda m: (getattr(m, "created", 0) or 0, not re.search(r"\d{4}-\d{2}-\d{2}", m.id)))
    else:
        skip = ("lite", "image", "tts", "live", "audio", "embedding", "exp", "thinking", "robotics", "computer")
        ok = [m for m in models if "gemini-" in m.id and "flash" in m.id and not any(w in m.id for w in skip)]

        def version(i):
            v = re.search(r"gemini-(\d+)(?:\.(\d+))?", i)
            return (int(v.group(1)), int(v.group(2) or 0)) if v else (0, 0)
        ok.sort(key=lambda m: (version(m.id), "preview" not in m.id))
    if not ok:
        raise ValueError("No suitable chat model found on this account. Type a model name instead")
    return ok[-1].id.removeprefix("models/")


def verify_ai(prov, key, typed_model=""):
    """Check the key (and model) with a cheap call; returns the model to use. Raises the API's errors."""
    c = make_client(prov, key)
    if prov == "claude":
        c.models.list(limit=1)
        return typed_model or MODEL
    models = list(c.models.list())
    if typed_model:
        if typed_model not in {m.id.removeprefix("models/") for m in models}:
            raise ValueError(f"{typed_model} isn't available on this key")
        return typed_model
    return pick_model(prov, models)


def connect_ai(prov, key, chosen_model, save=True):
    global client, provider, model
    if save:
        save_config(provider=prov, **{KEY_FIELD[prov]: key, "model_" + prov: chosen_model})
    client, provider, model = make_client(prov, key), prov, chosen_model
    history.clear()  # each service keeps the conversation in its own format


WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search"}  # runs on Anthropic's side


def system_prompt():
    facts = load_memory()
    prompt = SYSTEM
    if provider != "claude":
        prompt += "\n\nThere is no web_search tool on this service; answer from what you know and say so if unsure."
    if facts:
        prompt += "\n\nWhat you remember about the user:\n" + "\n".join(f"- {f}" for f in facts)
    return prompt


def ask(text: str, log=print) -> str:
    return (ask_claude if provider == "claude" else ask_openai)(text, log)


def ask_claude(text: str, log=print) -> str:
    history.append({"role": "user", "content": text})
    while True:
        resp = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=system_prompt(),
            tools=[t.to_dict() for t in TOOLS] + [WEB_SEARCH],
            messages=history,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if a request is declined, the API retries it on a fallback model
        )
        history.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "refusal":
            return "I'm afraid I can't help with that one, sir."
        for b in resp.content:
            if b.type == "server_tool_use":
                log(f"Searching the web: {(b.input or {}).get('query', '')}")
        calls = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason == "pause_turn":
            continue
        if not calls:
            return " ".join(b.text for b in resp.content if b.type == "text").strip()
        results = []
        for c in calls:
            log(DESCRIBE.get(c.name, lambda a: c.name)(c.input or {}))
            try:
                out = BY_NAME[c.name].call(c.input)
                results.append({"type": "tool_result", "tool_use_id": c.id, "content": out})
            except Exception as e:
                results.append({"type": "tool_result", "tool_use_id": c.id, "content": f"Error: {e}", "is_error": True})
        history.append({"role": "user", "content": results})


def openai_tools():
    """Our tools in the OpenAI function format (also used by Gemini's OpenAI-compatible endpoint)."""
    tools = []
    for t in TOOLS:
        d = t.to_dict()
        props = {k: {f: v for f, v in p.items() if f not in ("title", "default")}
                 for k, p in d["input_schema"].get("properties", {}).items()}
        fn = {"name": d["name"], "description": d["description"]}
        if props:  # Gemini rejects empty parameter objects
            fn["parameters"] = {"type": "object", "properties": props, "required": d["input_schema"].get("required", [])}
        tools.append({"type": "function", "function": fn})
    return tools


def ask_openai(text: str, log=print) -> str:
    """The same tool loop as ask_claude, for ChatGPT and Gemini."""
    history.append({"role": "user", "content": text})
    while True:
        resp = client.chat.completions.create(model=model, tools=openai_tools(),
                                              messages=[{"role": "system", "content": system_prompt()}] + history)
        msg = resp.choices[0].message
        history.append(msg.model_dump(exclude_none=True))  # keeps Gemini's thought signatures on tool calls
        if not msg.tool_calls:
            return (msg.content or "").strip()
        images = []
        for c in msg.tool_calls:
            try:
                args = json.loads(c.function.arguments or "{}")
                log(DESCRIBE.get(c.function.name, lambda a: c.function.name)(args))
                out = BY_NAME[c.function.name].call(args)
            except Exception as e:
                out = f"Error: {e}"
            if isinstance(out, list):  # a screenshot: tool messages can't hold images, so it follows as a user message
                images += [f"data:{b['source']['media_type']};base64,{b['source']['data']}" for b in out]
                out = "Screenshot taken; it is attached in the next message."
            history.append({"role": "tool", "tool_call_id": c.id, "content": out})
        if images:
            history.append({"role": "user", "content": [{"type": "text", "text": "Screenshot:"}] +
                            [{"type": "image_url", "image_url": {"url": u}} for u in images]})


# ---------- voice ----------

def listen() -> str:
    import speech_recognition as sr
    r = sr.Recognizer()
    with sr.Microphone() as mic:
        r.adjust_for_ambient_noise(mic, duration=0.4)
        try:
            audio = r.listen(mic, timeout=6, phrase_time_limit=20)
            return r.recognize_google(audio)  # free Google web speech, needs internet
        except (sr.WaitTimeoutError, sr.UnknownValueError):
            return ""


def speak(text: str) -> None:
    import edge_tts
    import pygame
    path = os.path.join(tempfile.gettempdir(), "nebula_reply.mp3")
    pygame.mixer.init()
    pygame.mixer.music.unload()  # release the previous file so it can be overwritten
    asyncio.run(edge_tts.Communicate(text, VOICE, rate="+5%", pitch="-4Hz").save(path))
    pygame.mixer.music.load(path)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        pygame.time.wait(50)


# ---------- window: HUD ----------
# Everything is laid out on a 1920x1080 design grid and scaled to the window.

THEME_KEYS = ("BG", "BG_GLOW", "PANEL", "FIELD", "LINE", "LINE_HI", "ACC", "ACC_HI", "ACC_DIM", "TEXT", "TEXT2", "MUTED")
THEMES = {
    "nebula":  ("#07040f", "#26103f", "#0d0820", "#170e33", "#2a1b52", "#4b2f8f",
                "#b06bff", "#e2c4ff", "#6a3fb0", "#f0e8ff", "#b7a5dd", "#6e5c99"),
    "arc":     ("#010812", "#06213d", "#03111f", "#061c33", "#0a3a5c", "#1663a0",
                "#1aa3ff", "#8fdcff", "#0d5d94", "#d4efff", "#7fb8dd", "#3f7096"),
    "crimson": ("#0c0305", "#3a0a12", "#170609", "#240b10", "#4a1520", "#8a2335",
                "#ff3b4e", "#ffb3bb", "#a3202f", "#ffe9ec", "#d9a0a8", "#8f5a62"),
    "emerald": ("#020a07", "#0a3324", "#05140e", "#0a2219", "#0f3d2c", "#1b6e4f",
                "#2ee6a0", "#b0ffe0", "#178a60", "#e4fff4", "#93d1b9", "#4f8a74"),
    "gold":    ("#0a0803", "#33260a", "#141006", "#221b0b", "#3d3212", "#7a6224",
                "#ffc13b", "#ffe6a8", "#a67c1f", "#fff6e0", "#d6c294", "#8c7a52"),
}
HOT = "#ff7a45"  # errors


def apply_theme(name):
    """Switch the color globals every drawing function reads."""
    globals().update(zip(THEME_KEYS, THEMES.get(name, THEMES["nebula"])))


BG, BG_GLOW, PANEL, FIELD, LINE, LINE_HI, ACC, ACC_HI, ACC_DIM, TEXT, TEXT2, MUTED = THEMES["nebula"]
HUD, HUD_SEMI, HUD_COND = "Bahnschrift", "Bahnschrift SemiBold", "Bahnschrift SemiBold Condensed"  # built into Windows
UI, MONO, ICONS = "Segoe UI", "Consolas", "Segoe MDL2 Assets"
NOTES = os.path.join(APPDATA, "NEBULA", "notes.txt")

# bottom dock: (glyph in Windows' icon font, name, what to open)
DOCK = [("", "Browser", "https://www.google.com"), ("", "YouTube", "https://www.youtube.com"),
        ("", "Music", "spotify"), ("", "Files", "explorer"), ("", "Phone", "call"),
        ("", "Mail", "https://mail.google.com"), ("", "Calculator", "calc"),
        ("", "Task Manager", "taskmgr"), ("", "Settings", "ms-settings:")]
LINKS = [("YouTube", "https://www.youtube.com"), ("Gmail", "https://mail.google.com"),
         ("Google", "https://www.google.com"), ("Wikipedia", "https://en.wikipedia.org"),
         ("Reddit", "https://www.reddit.com"), ("GitHub", "https://github.com"), ("Netflix", "https://www.netflix.com"),
         ("Twitch", "https://www.twitch.tv"), ("Amazon", "https://www.amazon.com"), ("Maps", "https://maps.google.com"),
         ("Translate", "https://translate.google.com"), ("Claude", "https://claude.ai")]


def rgba(color, a=255):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) + (a,)


def box(c, r):
    return (c - r, c - r, c + r, c + r)


def glow(img, radius):
    """Holographic glow: the image over two blurred copies of itself."""
    g = img.filter(ImageFilter.GaussianBlur(radius))
    return Image.alpha_composite(Image.alpha_composite(g, g), img)


def layer(size, draw, blur=0):
    """Anti-aliased square RGBA layer; draw(d, center, k) works at 2x and is scaled down."""
    k = 2
    img = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    draw(ImageDraw.Draw(img), size * k / 2, k)
    img = img.resize((size, size), Image.LANCZOS)
    return glow(img, blur) if blur else img


def wordmark_font(size):
    for name, variation in (("bahnschrift.ttf", b"Bold Condensed"), ("DejaVuSans-Bold.ttf", None)):
        try:
            f = ImageFont.truetype(name, size)
            if variation:
                try:
                    f.set_variation_by_name(variation)
                except Exception:
                    pass
            return f
        except OSError:
            continue
    return ImageFont.load_default(size)


def make_icon(size=256):
    """App icon: a glowing ring around a small spiral of stars on a dark tile."""
    k = 4
    n = size * k
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n - 1, n - 1), round(n * 0.22), fill=rgba(PANEL))
    d.arc(box(n / 2, n * 0.36), 0, 360, fill=rgba(ACC), width=round(n * 0.05))
    for i, (sx, sy) in enumerate(spiral(7)):
        r = n * (0.06 - i * 0.006)
        cx, cy = n / 2 + sx * n * 0.22, n / 2 + sy * n * 0.22
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rgba(ACC_HI))
    return img.resize((size, size), Image.LANCZOS)


def spiral(n):
    """Points on a two-arm spiral, the NEBULA mark: list of (x, y) within about -1..1."""
    pts = []
    for i in range(n):
        t = i / max(1, n - 1)
        a = t * 3.6 + (math.pi if i % 2 else 0)
        pts.append((math.cos(a) * t, math.sin(a) * t * 0.8))
    return pts


def dark_title_bar(root):
    """Dark Windows title bar in the page color, instead of the default white one."""
    try:
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        r, g, b = rgba(BG)[:3]
        for attr, value in ((20, 1), (35, b << 16 | g << 8 | r)):  # dark mode; caption color BG as 0x00BBGGRR
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:  # not Windows, or Windows 10 without caption colors
        pass


def local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))  # no packet is sent; this just picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return "offline"


def rate(b):
    return f"{b / 2**20:.1f} MB/s" if b >= 2**20 else f"{b / 1024:.1f} KB/s"


def size_gb(b):
    return f"{b / 2**30:.0f} GB" if b < 2**40 else f"{b / 2**40:.1f} TB"


def polar(cx, cy, r, a):
    """Point at radius r and angle a (degrees, clockwise from 3 o'clock, like PIL)."""
    return cx + math.cos(math.radians(a)) * r, cy + math.sin(math.radians(a)) * r


def radial_bar(cx, cy, r0, length, a, width_deg):
    """Corners of a bar pointing away from (cx, cy), in design units."""
    a0, a1 = a - width_deg / 2, a + width_deg / 2
    return [*polar(cx, cy, r0, a0), *polar(cx, cy, r0 + length, a0), *polar(cx, cy, r0 + length, a1),
            *polar(cx, cy, r0, a1)]


class Painter:
    """Draws the static HUD art in design units onto two anti-aliased layers: flat and glowing."""
    K = 2

    def __init__(self, w, h, ox, oy, U):
        self.w, self.h, self.ox, self.oy, self.U = w, h, ox, oy, U
        size = (w * self.K, h * self.K)
        self.flat, self.lit = Image.new("RGBA", size, (0, 0, 0, 0)), Image.new("RGBA", size, (0, 0, 0, 0))
        self.df, self.dl = ImageDraw.Draw(self.flat), ImageDraw.Draw(self.lit)

    def p(self, x, y):
        return ((self.ox + x * self.U) * self.K, (self.oy + y * self.U) * self.K)

    def s(self, n):
        return max(1, round(n * self.U * self.K))

    def d(self, lit):
        return self.dl if lit else self.df

    def ring(self, cx, cy, r, width, color, start=0, end=360, lit=True, alpha=255):
        x, y = self.p(cx, cy)
        R = r * self.U * self.K
        self.d(lit).arc((x - R, y - R, x + R, y + R), start, end, fill=rgba(color, alpha), width=self.s(width))

    def disc(self, cx, cy, r, color, lit=False, alpha=255):
        x, y = self.p(cx, cy)
        R = r * self.U * self.K
        self.d(lit).ellipse((x - R, y - R, x + R, y + R), fill=rgba(color, alpha))

    def line(self, pts, color, width=1, lit=False, alpha=255):
        self.d(lit).line([self.p(*q) for q in pts], fill=rgba(color, alpha), width=self.s(width))

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=1, lit=False):
        self.d(lit).rectangle((*self.p(x0, y0), *self.p(x1, y1)), fill=rgba(fill) if fill else None,
                              outline=rgba(outline) if outline else None, width=self.s(width))

    def ticks(self, cx, cy, r1, r2, n, color, start=0, end=360, width=1, major=0, lit=False, alpha=200):
        full = end - start == 360
        for i in range(n if full else n + 1):
            a = math.radians(start + (end - start) * i / n)
            inner = r1 - (r2 - r1) if major and i % major == 0 else r1
            self.line([(cx + math.cos(a) * inner, cy + math.sin(a) * inner),
                       (cx + math.cos(a) * r2, cy + math.sin(a) * r2)], color, width * (2 if major and i % major == 0 else 1),
                      lit, alpha)

    def sector(self, cx, cy, r0, r1, a0, a1):
        """Fan-shaped panel between two radii and two angles, with glowing edges."""
        steps = 24
        outer = [polar(cx, cy, r1, a0 + (a1 - a0) * i / steps) for i in range(steps + 1)]
        inner = [polar(cx, cy, r0, a1 - (a1 - a0) * i / steps) for i in range(steps + 1)]
        self.df.polygon([self.p(*q) for q in outer + inner], fill=rgba(PANEL, 235))
        self.line(outer + inner + [outer[0]], LINE_HI)
        self.line(outer, ACC, 2, lit=True)
        self.line([inner[-1], outer[0]], ACC, 2, lit=True)
        self.line([outer[-1], inner[0]], ACC, 2, lit=True)

    def radial(self, cx, cy, r0, r1, a, width_deg, color):
        pts = radial_bar(cx, cy, r0, r1 - r0, a, width_deg)
        self.df.polygon([self.p(pts[i], pts[i + 1]) for i in range(0, 8, 2)], fill=rgba(color))

    def frame(self, x0, y0, x1, y1, cut=16):
        """Panel: dark fill, steel outline with a cut corner, glowing corner brackets."""
        pts = [(x0, y0), (x1 - cut, y0), (x1, y0 + cut), (x1, y1), (x0 + cut, y1), (x0, y1 - cut)]
        self.df.polygon([self.p(*q) for q in pts], fill=rgba(PANEL))
        self.line(pts + [pts[0]], LINE_HI)
        b = 18
        self.line([(x0, y0 + b), (x0, y0), (x0 + b, y0)], ACC, 2, lit=True)
        self.line([(x1 - b, y1), (x1, y1), (x1, y1 - b)], ACC, 2, lit=True)
        self.line([(x1 - cut, y0), (x1, y0 + cut)], ACC, 2, lit=True)

    def text(self, x, y, txt, size, color, spacing=0, stripes=False):
        """Glowing display text, centred on (x, y); optional horizontal scan-line stripes."""
        f = wordmark_font(self.s(size))
        widths = [self.dl.textlength(ch, font=f) for ch in txt]
        total = sum(widths) + self.s(spacing) * (len(txt) - 1)
        X, Y = self.p(x, y)
        cx = X - total / 2
        top, bottom = Y, Y
        for ch, w in zip(txt, widths):
            self.dl.text((cx, Y), ch, font=f, fill=rgba(color), anchor="lm")
            bb = self.dl.textbbox((cx, Y), ch, font=f, anchor="lm")
            top, bottom = min(top, bb[1]), max(bottom, bb[3])
            cx += w + self.s(spacing)
        if stripes:
            step = self.s(7)
            for yy in range(int(top) + step // 2, int(bottom), step):
                self.dl.line([(X - total / 2 - 4, yy), (X + total / 2 + 4, yy)], fill=(0, 0, 0, 0), width=self.s(1.5))

    def render(self, core_xy):
        w, h = self.w, self.h
        # base: deep navy with a soft blue haze behind the core
        haze = Image.new("RGB", (64, 36), rgba(BG)[:3])
        hd = ImageDraw.Draw(haze)
        cx, cy = core_xy[0] / w * 64, core_xy[1] / h * 36
        lo, hi = rgba(BG), rgba(BG_GLOW)
        for i in range(24, 0, -1):  # opaque rings blending from BG to BG_GLOW toward the core
            t = 0.6 * (1 - i / 24) ** 1.6
            hd.ellipse((cx - i * 1.6, cy - i, cx + i * 1.6, cy + i), fill=tuple(round(a + (b - a) * t) for a, b in zip(lo[:3], hi[:3])))
        base = haze.resize((w, h), Image.BILINEAR).convert("RGBA")
        flat = self.flat.resize((w, h), Image.LANCZOS)
        lit = self.lit.resize((w, h), Image.LANCZOS)
        g = lit.filter(ImageFilter.GaussianBlur(max(2, 7 * self.U)))
        for part in (flat, g, g, lit):
            base = Image.alpha_composite(base, part)
        return base


class Core:
    """The animated ring core. Spins faster while NEBULA listens, thinks or speaks."""
    SPEED = {"idle": 1.0, "listening": 1.0, "thinking": 2.0, "speaking": 0.8}  # per frame; idle runs at 10 fps

    def __init__(self, canvas):
        self.cv, self.state, self.t, self.size = canvas, "idle", 0.0, 0
        self.item = canvas.create_image(0, 0)
        self.label = canvas.create_text(0, 0, text="IDLE")

    def build(self, size, bg, U):
        """bg: the HUD background behind the core, so frames can be opaque (much faster for Tk)."""
        self.size, self.bg = size, bg

        def ticks(d, c, k):
            for i in range(120):
                a = math.radians(i * 3)
                inner = 0.88 if i % 10 == 0 else 0.92
                d.line([(c + math.cos(a) * c * 0.97, c + math.sin(a) * c * 0.97),
                        (c + math.cos(a) * c * inner, c + math.sin(a) * c * inner)],
                       fill=rgba(ACC_DIM, 230 if i % 10 == 0 else 150), width=k * (2 if i % 10 == 0 else 1))

        def segments(d, c, k):
            for a0, a1 in ((0, 52), (64, 140), (152, 170), (196, 292), (306, 346)):
                d.arc(box(c, c * 0.83), a0, a1, fill=rgba(ACC, 235), width=round(c * 0.035))

        def dashes(d, c, k):
            for i in range(90):
                d.arc(box(c, c * 0.73), i * 4, i * 4 + 1.6, fill=rgba(ACC_DIM, 220), width=round(c * 0.012))
            for a0, a1 in ((10, 40), (130, 150), (250, 262)):
                d.arc(box(c, c * 0.68), a0, a1, fill=rgba(ACC_HI), width=round(c * 0.018))

        def reactor(alpha):
            def draw(d, c, k):
                for i in range(12):
                    d.arc(box(c, c * 0.55), i * 30 + 3, i * 30 + 27, fill=rgba(ACC, alpha), width=round(c * 0.07))
            return draw

        def center(d, c, k):
            d.ellipse(box(c, c * 0.42), fill=(2, 10, 22, 240), outline=rgba(LINE_HI), width=k)
            d.arc(box(c, c * 0.36), 0, 360, fill=rgba(ACC_DIM, 140), width=k)
            for i, (sx, sy) in enumerate(spiral(9)):  # the NEBULA spiral
                x, y, r = c + sx * c * 0.2, c + sy * c * 0.2 - c * 0.06, c * (0.03 - i * 0.002)
                d.ellipse((x - r, y - r, x + r, y + r), fill=rgba(ACC_HI if i else "#ffffff"))

        blur = max(2, round(5 * U))
        self.layers = [(layer(size, ticks), 0.4), (layer(size, segments, blur), -1.2), (layer(size, dashes, blur), 2.2)]
        self.reactor = [layer(size, reactor(a), blur) for a in (110, 170, 255)]
        self.center = layer(size, center)
        self.photo = ImageTk.PhotoImage("RGB", (size, size))
        self.cv.itemconfig(self.item, image=self.photo)
        self.cv.itemconfig(self.label, font=(HUD_SEMI, -max(8, round(15 * U))), fill=ACC_HI)

    def place(self, x, y):
        self.cv.coords(self.item, x, y)
        self.cv.coords(self.label, x, y + self.size * 0.1)
        self.cv.tag_raise(self.item)
        self.cv.tag_raise(self.label)

    def set_state(self, state):
        self.state = state if state in self.SPEED else "idle"
        self.cv.itemconfig(self.label, text=self.state.upper())

    def tick(self):
        if self.size:
            self.t += self.SPEED[self.state]
            frame = self.bg.copy()
            for img, speed in self.layers:
                frame.alpha_composite(img.rotate(self.t * speed % 360, resample=Image.BILINEAR))
            if self.state == "speaking":
                level = 1 + round(math.sin(self.t * 0.35))  # pulses like a voice
            else:
                level = 2 if self.state != "idle" else 1
            frame.alpha_composite(self.reactor[level].rotate(-self.t * 0.6 % 360, resample=Image.BILINEAR))
            frame.alpha_composite(self.center)
            self.photo.paste(frame.convert("RGB"))
        self.cv.after(100 if self.state == "idle" else 40, self.tick)  # idle: slow and light on the CPU


class App:
    PLACEHOLDER = "Speak or type a command"

    def __init__(self, root: tk.Tk):
        global ui
        ui = self
        self.theme = load_config().get("theme", "nebula")
        apply_theme(self.theme)
        self.root, self.busy, self.greeted, self.ph = root, False, False, False
        self.gated = False  # True while NEBULA has no working API key: the key setup fills the screen
        self.voice_on = tk.BooleanVar(value=True)
        self.weather, self.news, self.tab = ("", "", ""), [], "comms"
        self.net_last = psutil.net_io_counters()
        self.net_rate = (0, 0)
        self.ip = local_ip()
        self.ids, self.day = {}, time.localtime().tm_mday
        root.title(f"NEBULA v{VERSION}")
        root.geometry("1280x720")
        root.minsize(1024, 600)
        root.configure(bg=BG)
        try:
            root.state("zoomed")  # start maximized on Windows
        except tk.TclError:
            pass
        self.icons = [ImageTk.PhotoImage(make_icon(n)) for n in (64, 32, 16)]
        root.iconphoto(True, *self.icons)
        dark_title_bar(root)
        root.bind("<F11>", lambda e: root.attributes("-fullscreen", not root.attributes("-fullscreen")))
        root.bind("<Escape>", lambda e: root.attributes("-fullscreen", False))
        root.bind("<Control-space>", lambda e: self.talk())

        self.cv = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.bg_item = self.cv.create_image(0, 0, anchor="nw")
        self.core = Core(self.cv)
        self.build_widgets()
        self.layout_job = None
        self.cv.bind("<Configure>", lambda e: self.schedule_layout())
        root.after(100, self.start)
        root.after(200, self.core.tick)
        root.after(1000, self.update_stats)
        self.video = None  # (video id, thumbnail bytes, title)
        saved = load_config().get("video")
        if saved:
            threading.Thread(target=self.load_video, args=(saved,), daemon=True).start()
        for fn in (self.fetch_weather, self.fetch_news):
            threading.Thread(target=fn, daemon=True).start()

    # ----- design grid -----

    def X(self, x):
        return self.ox + x * self.U

    def Y(self, y):
        return self.oy + y * self.U

    def u(self, n):
        return max(1, round(n * self.U))

    def font(self, size, family=HUD):
        return (family, -max(7, round(size * self.U)))

    def t(self, x, y, txt="", color=None, size=14, family=HUD, anchor="w", key=None, angle=0, width=0):
        color = color or TEXT
        item = self.cv.create_text(self.X(x), self.Y(y), text=txt, fill=color, font=self.font(size, family),
                                   anchor=anchor, angle=angle, width=self.u(width) if width else 0, tags="hud")
        if key:
            self.ids[key] = item
        return item

    def clickable(self, item, fn, color=None, hover=None):
        color, hover = color or TEXT2, hover or ACC_HI
        self.cv.tag_bind(item, "<Button-1>", lambda e: fn())
        self.cv.tag_bind(item, "<Enter>", lambda e: (self.cv.itemconfig(item, fill=hover), self.cv.config(cursor="hand2")))
        self.cv.tag_bind(item, "<Leave>", lambda e: (self.cv.itemconfig(item, fill=color), self.cv.config(cursor="")))

    def place(self, item, x, y, w=None, h=None):
        self.cv.coords(item, self.X(x), self.Y(y))
        if w:
            self.cv.itemconfig(item, width=self.u(w))
        if h:
            self.cv.itemconfig(item, height=self.u(h))

    # ----- widgets that sit on the canvas -----

    def entry(self, size, **kw):
        return tk.Entry(self.cv, bg=PANEL, fg=TEXT, insertbackground=ACC, bd=0, highlightthickness=0,
                        font=(UI, -size), **kw)

    def build_widgets(self):
        cv = self.cv
        self.log = tk.Text(cv, wrap="word", bg=PANEL, fg=TEXT, bd=0, padx=0, pady=0, state="disabled",
                           highlightthickness=0, cursor="arrow", takefocus=0)
        self.notes = tk.Text(cv, wrap="word", bg=PANEL, fg=TEXT, bd=0, padx=0, pady=0, highlightthickness=0,
                             insertbackground=ACC, undo=True)
        try:
            with open(NOTES, encoding="utf-8") as f:
                self.notes.insert("1.0", f.read())
        except OSError:
            pass
        self.notes.bind("<KeyRelease>", lambda e: self.save_notes_soon())
        self.notes_job = None
        self.log_item = cv.create_window(0, 0, window=self.log, anchor="nw")
        self.notes_item = cv.create_window(0, 0, window=self.notes, anchor="nw", state="hidden")
        self.build_call_tab()

        self.cmd = self.entry(16)
        self.cmd.bind("<Return>", lambda e: self.send())
        self.cmd.bind("<Key>", self.clear_placeholder)
        self.cmd.bind("<FocusOut>", lambda e: self.show_placeholder())
        self.cmd_item = cv.create_window(0, 0, window=self.cmd, anchor="w")
        self.show_placeholder()

        self.search = self.entry(13)
        self.search.config(bg=FIELD)
        self.search.bind("<Return>", lambda e: self.google())
        self.search_item = cv.create_window(0, 0, window=self.search, anchor="w")

        self.video_entry = self.entry(12)
        self.video_entry.config(bg=FIELD)
        self.video_entry.bind("<Return>", lambda e: self.set_video(self.video_entry.get()))
        self.video_entry.bind("<FocusIn>", lambda e: self.video_hint(False))
        self.video_entry.bind("<FocusOut>", lambda e: self.video_hint(True))
        self.vph = False
        self.video_hint(True)
        self.video_item = cv.create_window(0, 0, window=self.video_entry, anchor="w")

        # API key setup, shown in the comms panel until NEBULA is connected
        self.setup = tk.Frame(cv, bg=PANEL)
        self.setup_title = tk.Label(self.setup, text="CONNECT AN AI TO START", bg=PANEL, fg=ACC_HI, anchor="w")
        self.setup_title.pack(fill="x")
        self.setup_text = tk.Label(self.setup, text="NEBULA runs on Claude, ChatGPT or Gemini. Pick one and paste its "
                                   "API key. Keys stay on this PC.", bg=PANEL, fg=TEXT2, anchor="w", justify="left")
        self.setup_text.pack(fill="x", pady=(4, 8))
        prov_row = self.prov_row = tk.Frame(self.setup, bg=PANEL)
        prov_row.pack(fill="x", pady=(0, 8))
        self.prov_btns = {}
        for name, (label, _, _) in PROVIDERS.items():
            b = self.prov_btns[name] = self.flat_button(prov_row, label, lambda n=name: self.pick_provider(n))
            b.pack(side="left", padx=(0, 6))
        fields = self.themed_widget(tk.Frame, self.setup, "frame")
        fields.pack(fill="x")
        fields.columnconfigure(1, weight=1)
        self.key_entry = tk.Entry(fields, show="•", bg=FIELD, fg=TEXT, insertbackground=ACC, bd=0,
                                  highlightthickness=1, highlightbackground=LINE_HI, highlightcolor=ACC)
        self.model_entry = tk.Entry(fields, bg=FIELD, fg=TEXT, insertbackground=ACC, bd=0,
                                    highlightthickness=1, highlightbackground=LINE_HI, highlightcolor=ACC)
        for row, (label, entry) in enumerate((("API key", self.key_entry), ("Model", self.model_entry))):
            self.themed_widget(tk.Label, fields, "text2", text=label, anchor="w").grid(
                row=row * 2, column=0, sticky="w", padx=(0, 10))
            entry.grid(row=row * 2, column=1, sticky="ew", ipady=4, pady=(0 if row == 0 else 6, 0))
            entry.bind("<Return>", lambda e: self.connect())
        self.model_hint = tk.Label(fields, text="Optional. Leave empty for the newest model", bg=PANEL, fg=MUTED,
                                   anchor="w")
        self.model_hint.grid(row=3, column=1, sticky="w")
        self.key_error = tk.Label(self.setup, text="", bg=PANEL, fg=HOT, anchor="w")
        self.key_error.pack(fill="x", pady=(0, 4))
        row = self.setup_row = tk.Frame(self.setup, bg=PANEL)
        row.pack(fill="x")
        self.connect_btn = self.flat_button(row, "CONNECT", self.connect, primary=True)
        self.connect_btn.pack(side="left")
        self.cancel_btn = self.flat_button(row, "CANCEL", self.show_chat)
        self.get_key = tk.Label(row, text="", bg=PANEL, fg=TEXT2, cursor="hand2")
        self.get_key.pack(side="right")
        self.get_key.bind("<Button-1>", lambda e: webbrowser.open(PROVIDERS[self.setup_provider][1]))
        self.setup_provider = provider
        self.setup_item = cv.create_window(0, 0, window=self.setup, anchor="nw", state="hidden")

    def themed_widget(self, cls, parent, role, **kw):
        """A Tk widget whose colors and font follow the theme; role picks which (see style_themed)."""
        w = cls(parent, **kw)
        self.themed.append((w, role))
        return w

    def build_call_tab(self):
        """CALL tab: NEBULA's own number (Twilio): calls, texts, contacts and an inbox."""
        self.themed = []
        T = self.themed_widget
        f = self.call_frame = T(tk.Frame, self.cv, "frame")
        self.call_item = self.cv.create_window(0, 0, window=f, anchor="nw", state="hidden")

        # first-time setup
        st = self.call_setup = T(tk.Frame, f, "frame")
        T(tk.Label, st, "title", text="GIVE NEBULA A PHONE NUMBER", anchor="w").pack(fill="x")
        self.call_setup_text = T(tk.Label, st, "text2", anchor="w", justify="left",
                                 text="NEBULA's number comes from Twilio. Make an account at twilio.com, buy a "
                                      "number, then paste these from the Twilio console.")
        self.call_setup_text.pack(fill="x", pady=(4, 8))
        grid = T(tk.Frame, st, "frame")
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.phone_fields = {}
        for row, (label, key, secret) in enumerate((("Account SID", "twilio_sid", False),
                                                    ("Auth Token", "twilio_token", True),
                                                    ("NEBULA's number", "twilio_number", False),
                                                    ("Your mobile", "my_phone", False))):
            T(tk.Label, grid, "text2", text=label, anchor="w").grid(row=row, column=0, sticky="w", padx=(0, 10), pady=2)
            e = self.phone_fields[key] = T(tk.Entry, grid, "entry", show="\u2022" if secret else "")
            e.grid(row=row, column=1, sticky="ew", pady=2, ipady=3)
            e.bind("<Return>", lambda ev: self.save_phone())
        self.call_setup_error = T(tk.Label, st, "error", text="", anchor="w")
        self.call_setup_error.pack(fill="x", pady=(4, 4))
        row = T(tk.Frame, st, "frame")
        row.pack(fill="x")
        self.call_buttons = [self.flat_button(row, "SAVE NUMBER", self.save_phone, primary=True)]
        self.call_buttons[-1].pack(side="left")
        self.call_cancel = self.flat_button(row, "CANCEL", self.show_call_main)
        self.call_buttons.append(self.call_cancel)
        link = T(tk.Label, row, "link", text="Open the Twilio console", cursor="hand2")
        link.pack(side="right")
        link.bind("<Button-1>", lambda e: webbrowser.open("https://console.twilio.com"))

        # once set up
        mn = self.call_main = T(tk.Frame, f, "frame")
        top = T(tk.Frame, mn, "frame")
        top.pack(fill="x")
        T(tk.Label, top, "muted", text="NEBULA'S NUMBER").pack(side="left")
        self.my_number_label = T(tk.Label, top, "value", text="")
        self.my_number_label.pack(side="left", padx=(8, 0))
        change = T(tk.Label, top, "link", text="CHANGE", cursor="hand2")
        change.pack(side="right")
        change.bind("<Button-1>", lambda e: self.show_call_setup())
        grid = T(tk.Frame, mn, "frame")
        grid.pack(fill="x", pady=(6, 0))
        grid.columnconfigure(1, weight=1)
        T(tk.Label, grid, "text2", text="To", anchor="w").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=2)
        self.call_to = T(tk.Entry, grid, "entry")
        self.call_to.grid(row=0, column=1, sticky="ew", pady=2, ipady=3)
        T(tk.Label, grid, "text2", text="Message", anchor="w").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=2)
        self.call_msg = T(tk.Entry, grid, "entry")
        self.call_msg.grid(row=1, column=1, sticky="ew", pady=2, ipady=3)
        row = T(tk.Frame, mn, "frame")
        row.pack(fill="x", pady=(6, 0))
        for label, fn, primary in (("SPEAK CALL", lambda: self.phone_action("speak"), True),
                                   ("CONNECT ME", lambda: self.phone_action("connect"), False),
                                   ("TEXT", lambda: self.phone_action("text"), False),
                                   ("HANG UP", lambda: self.phone_action("hangup"), False)):
            b = self.flat_button(row, label, fn, primary)
            b.pack(side="left", padx=(0, 6))
            self.call_buttons.append(b)
        self.call_status = T(tk.Label, mn, "muted", anchor="w", justify="left",
                             text="SPEAK CALL: NEBULA calls and says the message.  CONNECT ME: your mobile rings, "
                                  "then NEBULA connects you.")
        self.call_status.pack(fill="x", pady=(4, 4))
        lists = T(tk.Frame, mn, "frame")
        lists.pack(fill="both", expand=True)
        lists.columnconfigure(0, weight=1)
        lists.columnconfigure(1, weight=1)
        T(tk.Label, lists, "muted", text="CONTACTS", anchor="w").grid(row=0, column=0, sticky="w")
        T(tk.Label, lists, "muted", text="TEXTS RECEIVED", anchor="w").grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.contacts_list = T(tk.Listbox, lists, "list", height=4, activestyle="none", exportselection=False)
        self.contacts_list.grid(row=1, column=0, sticky="nsew")
        self.contacts_list.bind("<Double-Button-1>", lambda e: self.pick_contact())
        self.inbox_list = T(tk.Listbox, lists, "list", height=4, activestyle="none", exportselection=False)
        self.inbox_list.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        crow = T(tk.Frame, lists, "frame")
        crow.grid(row=2, column=0, sticky="w", pady=(4, 0))
        for label, fn in (("SAVE AS CONTACT", self.add_contact), ("DELETE", self.delete_contact)):
            b = self.flat_button(crow, label, fn)
            b.pack(side="left", padx=(0, 6))
            self.call_buttons.append(b)
        self.seen_texts = None
        self.refresh_contacts()
        (self.show_call_main if load_config().get("twilio_number") else self.show_call_setup)()
        threading.Thread(target=self.poll_texts, daemon=True).start()

    def style_themed(self):
        f = lambda n, fam=UI: (fam, -self.u(n))
        roles = {"frame": dict(bg=PANEL), "title": dict(bg=PANEL, fg=ACC_HI, font=f(15, HUD_SEMI)),
                 "text2": dict(bg=PANEL, fg=TEXT2, font=f(12)), "muted": dict(bg=PANEL, fg=MUTED, font=f(11, HUD_SEMI)),
                 "value": dict(bg=PANEL, fg=TEXT, font=f(17, HUD_COND)), "error": dict(bg=PANEL, fg=HOT, font=f(12)),
                 "link": dict(bg=PANEL, fg=TEXT2, font=f(11, HUD_SEMI)),
                 "entry": dict(bg=FIELD, fg=TEXT, insertbackground=ACC, bd=0, highlightthickness=1,
                               highlightbackground=LINE_HI, highlightcolor=ACC, font=f(13)),
                 "list": dict(bg=FIELD, fg=TEXT, bd=0, highlightthickness=1, highlightbackground=LINE_HI,
                              selectbackground=ACC, selectforeground=BG, font=f(12))}
        for w, role in self.themed:
            w.config(**roles[role])
        for w in (self.call_setup_text, self.call_status):
            w.config(wraplength=self.u(530))
        for b in self.call_buttons:
            self.style_button(b)
            b.config(font=f(11, HUD_SEMI), padx=self.u(10), pady=self.u(4))

    # ----- phone -----

    def show_call_setup(self):
        cfg = load_config()
        for key, e in self.phone_fields.items():
            e.delete(0, "end")
            e.insert(0, cfg.get(key, ""))
        self.call_main.pack_forget()
        self.call_setup.pack(fill="both", expand=True)
        if cfg.get("twilio_number"):
            self.call_cancel.pack(side="left", padx=(6, 0))
        else:
            self.call_cancel.pack_forget()

    def show_call_main(self):
        self.my_number_label.config(text=load_config().get("twilio_number", ""))
        self.call_setup.pack_forget()
        self.call_main.pack(fill="both", expand=True)

    def save_phone(self):
        vals = {k: e.get().strip() for k, e in self.phone_fields.items()}
        try:
            if not vals["twilio_sid"].startswith("AC") or not vals["twilio_token"]:
                raise ValueError("Paste the Account SID (starts with AC) and the Auth Token")
            vals["twilio_number"] = resolve_number(vals["twilio_number"])
            if vals["my_phone"]:
                vals["my_phone"] = resolve_number(vals["my_phone"])
        except ValueError as e:
            self.call_setup_error.config(text=str(e), fg=HOT)
            return
        self.call_setup_error.config(text="Checking with Twilio\u2026", fg=MUTED)

        def work():
            try:
                found = twilio("IncomingPhoneNumbers.json?" + urllib.parse.urlencode({"PhoneNumber": vals["twilio_number"]}),
                               sid=vals["twilio_sid"], token=vals["twilio_token"])
                error = "" if found.get("incoming_phone_numbers") else "That number isn't on this Twilio account"
            except (RuntimeError, OSError) as e:
                error = str(e)

            def done():
                if error:
                    self.call_setup_error.config(text=error, fg=HOT)
                    return
                save_config(**vals)
                self.call_setup_error.config(text="")
                self.seen_texts = None
                self.show_call_main()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def phone_action(self, kind):
        who, msg = self.call_to.get().strip(), self.call_msg.get().strip()
        if kind in ("speak", "text") and not msg:
            self.call_status.config(text="Type the message first", fg=HOT)
            return
        self.call_status.config(text="Working\u2026", fg=MUTED)

        def work():
            try:
                if kind == "hangup":
                    result = hang_up.call({})
                elif kind == "text":
                    result = send_text.call({"who": who, "message": msg})
                else:
                    result = f"Calling {place_call(who, msg if kind == 'speak' else '')}"
                color = TEXT2
            except (RuntimeError, ValueError, OSError) as e:
                result, color = str(e), HOT
            self.root.after(0, lambda: self.call_status.config(text=result, fg=color))
        threading.Thread(target=work, daemon=True).start()

    def refresh_contacts(self):
        self.contacts_list.delete(0, "end")
        for name, number in sorted(load_contacts().items(), key=lambda kv: kv[0].lower()):
            self.contacts_list.insert("end", f"{name}   {number}")

    def selected_contact(self):
        sel = self.contacts_list.curselection()
        return self.contacts_list.get(sel[0]).split("   ")[0] if sel else None

    def pick_contact(self):
        name = self.selected_contact()
        if name:
            self.call_to.delete(0, "end")
            self.call_to.insert(0, name)

    def add_contact(self):
        try:
            number = resolve_number(self.call_to.get())
        except ValueError as e:
            self.call_status.config(text=str(e), fg=HOT)
            return
        name = simpledialog.askstring("NEBULA", f"Name for {number}:", parent=self.root)
        if name and name.strip():
            save_contact.call({"name": name, "number": number})

    def delete_contact(self):
        name = self.selected_contact()
        if name and messagebox.askyesno("NEBULA", f"Delete {name} from contacts?", parent=self.root):
            contacts = load_contacts()
            contacts.pop(name, None)
            save_contacts(contacts)
            self.refresh_contacts()

    def poll_texts(self):
        """Check NEBULA's number for new texts every minute and announce them."""
        while True:
            if load_config().get("twilio_number"):
                try:
                    texts = recent_texts(10)
                    self.root.after(0, self.show_texts, texts)
                except (RuntimeError, OSError):
                    pass
            time.sleep(60)

    def show_texts(self, texts):
        names = {v: k for k, v in load_contacts().items()}
        self.inbox_list.delete(0, "end")
        for _, frm, body in texts:
            self.inbox_list.insert("end", f"{names.get(frm, frm)}: {body}")
        new = [t for t in texts if self.seen_texts is not None and t[0] not in self.seen_texts]
        self.seen_texts = {t[0] for t in texts} | (self.seen_texts or set())
        for _, frm, body in reversed(new):
            self.write("nebula", f"New text from {names.get(frm, frm)}: {body}")
            self.root.bell()

    @staticmethod
    def button_colors(primary):
        return (ACC, BG, ACC_HI) if primary else (FIELD, TEXT, LINE)  # fill, text, hover

    def flat_button(self, parent, text, command, primary=False):
        b = tk.Label(parent, text=text, padx=14, pady=6, cursor="hand2", takefocus=1, highlightthickness=1)
        b.primary = primary
        for ev in ("<Button-1>", "<Return>", "<space>"):
            b.bind(ev, lambda e: command())
        b.bind("<Enter>", lambda e: b.config(bg=self.button_colors(b.primary)[2]))
        b.bind("<Leave>", lambda e: b.config(bg=self.button_colors(b.primary)[0]))
        self.style_button(b)
        return b

    def style_button(self, b):
        fill, fg, _ = self.button_colors(b.primary)
        if getattr(b, "selected", False):  # a chosen option: outlined in the accent
            b.config(bg=fill, fg=ACC_HI, highlightbackground=ACC, highlightcolor=ACC)
        else:
            b.config(bg=fill, fg=fg, highlightbackground=fill, highlightcolor=TEXT)

    # ----- themes -----

    def set_theme(self, name):
        self.theme = name
        apply_theme(name)
        save_config(theme=name)
        self.restyle()
        self.layout()

    def next_theme(self):
        names = list(THEMES)
        self.set_theme(names[(names.index(self.theme) + 1) % len(names)] if self.theme in names else "nebula")

    def restyle(self):
        """Recolor the Tk widgets; the canvas art is redrawn by layout()."""
        self.root.configure(bg=BG)
        self.cv.configure(bg=BG)
        for w in (self.log, self.notes):
            w.config(bg=PANEL, fg=TEXT, insertbackground=ACC)
        self.cmd.config(bg=PANEL, fg=MUTED if self.ph else TEXT, insertbackground=ACC)
        self.search.config(bg=FIELD, fg=TEXT, insertbackground=ACC)
        self.video_entry.config(bg=FIELD, fg=MUTED if self.vph else TEXT, insertbackground=ACC)
        for w in (self.setup, self.setup_row, self.prov_row, self.key_error, self.get_key, self.model_hint):
            w.config(bg=PANEL)
        self.model_hint.config(fg=MUTED)
        self.model_entry.config(bg=FIELD, fg=TEXT, insertbackground=ACC, highlightbackground=LINE_HI, highlightcolor=ACC)
        self.setup_title.config(bg=PANEL, fg=ACC_HI)
        self.setup_text.config(bg=PANEL, fg=TEXT2)
        self.get_key.config(fg=TEXT2)
        self.key_entry.config(bg=FIELD, fg=TEXT, insertbackground=ACC, highlightbackground=LINE_HI, highlightcolor=ACC)
        for b in (self.connect_btn, self.cancel_btn, *self.prov_btns.values()):
            self.style_button(b)
        self.icons = [ImageTk.PhotoImage(make_icon(n)) for n in (64, 32, 16)]
        self.root.iconphoto(True, *self.icons)
        dark_title_bar(self.root)

    def remind(self, message):
        """Called from a timer thread when a reminder is due."""
        def show():
            self.write("nebula", f"Reminder, sir: {message}")
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(800, lambda: self.root.attributes("-topmost", False))
            self.root.bell()
        self.root.after(0, show)
        if self.voice_on.get():
            try:
                speak(f"Reminder, sir: {message}")
            except Exception:
                pass

    # ----- layout -----

    def schedule_layout(self):
        if self.layout_job:
            self.root.after_cancel(self.layout_job)
        self.layout_job = self.root.after(80, self.layout)

    def layout(self):
        cv = self.cv
        W, H = cv.winfo_width(), cv.winfo_height()
        if W < 50 or H < 50:
            return
        self.U = min(W / 1920, H / 1080)
        self.ox, self.oy = (W - 1920 * self.U) / 2, (H - 1080 * self.U) / 2
        cv.delete("hud")
        self.ids, self.dyn = {}, {}
        p = Painter(W, H, self.ox, self.oy, self.U)
        now = time.localtime()

        # top strip: the days of this month, today lit
        days = calendar.monthrange(now.tm_year, now.tm_mon)[1]
        p.line([(20, 42), (1900, 42)], LINE_HI)
        for d in range(1, days + 1):
            x = 34 + 1852 * (d - 1) / (days - 1)
            today = d == now.tm_mday
            if today:
                p.rect(x - 22, 6, x + 22, 38, outline=ACC, width=2, lit=True)
                p.line([(x - 22, 42), (x + 22, 42)], ACC, 3, lit=True)
            self.t(x, 22, f"{d:02d}", TEXT if today else ACC, 22, HUD_COND, "center")

        # ---- left column ----
        # date ring
        p.ring(120, 150, 82, 8, ACC)
        p.ticks(120, 150, 64, 70, 60, ACC_DIM, major=5)
        p.ring(120, 150, 92, 1, LINE_HI, lit=False)
        self.t(120, 112, time.strftime("%B", now).upper(), TEXT2, 18, HUD_SEMI, "center")
        self.t(120, 162, f"{now.tm_mday:02d}", TEXT, 64, HUD_COND, "center")
        p.frame(214, 64, 322, 128, cut=10)
        self.t(228, 84, "", TEXT2, 15, HUD_SEMI, key="weekday")
        self.t(228, 110, "", TEXT, 22, HUD_COND, key="clock")

        # drives
        p.frame(20, 250, 322, 370)
        self.t(36, 266, "STORAGE", ACC_HI, 12, HUD_SEMI)
        self.drives = []
        parts = [x for x in psutil.disk_partitions(all=False) if "cdrom" not in x.opts][:2]
        for i, part in enumerate(parts):
            y = 302 + i * 44
            name = part.device.rstrip("\\")[:2] if os.name == "nt" else part.mountpoint[:6]
            self.t(36, y, name, ACC, 26, HUD_COND)
            total = self.t(96, y - 10, "", TEXT2, 12)
            free = self.t(96, y + 10, "", TEXT, 12)
            p.rect(206, y - 3, 306, y + 3, fill=LINE)
            bar = cv.create_rectangle(0, 0, 0, 0, fill=ACC, outline="", tags="hud")
            self.drives.append((part.mountpoint, total, free, bar, (206, y - 3, 306, y + 3)))

        # energy ring (filled live) with uptime and processes
        p.ring(100, 445, 64, 1, LINE_HI, lit=False)
        p.ring(100, 445, 52, 7, LINE, lit=False)
        self.dyn["energy"] = (100, 445, 52, 7)
        self.t(100, 425, "ENERGY", TEXT2, 12, HUD_SEMI, "center")
        self.t(100, 450, "", TEXT, 24, HUD_COND, "center", key="energy")
        self.t(100, 474, "", TEXT2, 10, HUD, "center", key="energy_sub")
        for i, (label, key) in enumerate((("UPTIME", "uptime"), ("PROCESSES", "procs"))):
            self.t(184, 420 + i * 52, label, TEXT2, 12, HUD_SEMI)
            self.t(184, 442 + i * 52, "", TEXT, 20, HUD_COND, key=key)

        # network ring
        p.ring(150, 590, 66, 6, ACC)
        p.ticks(150, 590, 74, 80, 48, ACC_DIM, major=4)
        p.ring(150, 590, 52, 1, ACC_DIM, lit=False)
        for i, (label, key) in enumerate((("UP", "up"), ("DOWN", "down"))):
            self.t(150, 562 + i * 30, label, TEXT2, 11, HUD_SEMI, "center")
            self.t(150, 578 + i * 30, "", TEXT, 16, HUD_COND, "center", key=key)
        self.t(36, 590, "NET", ACC, 14, HUD_SEMI, "center", angle=90)
        self.t(36, 684, "IP", ACC, 16, HUD_SEMI)
        self.t(64, 684, self.ip, TEXT, 18, HUD_COND)

        # power actions
        for i, (glyph, label, fn) in enumerate((("", "LOCK", self.lock), ("", "RESTART", self.restart),
                                                ("", "SHUT DOWN", self.shutdown))):
            y = 724 + i * 30
            p.ring(44, y, 11, 1.5, ACC)
            icon = self.t(44, y, glyph, ACC_HI, 11, ICONS, "center")
            label_item = self.t(66, y, label, TEXT2, 14, HUD_SEMI)
            self.clickable(label_item, fn)
            self.cv.tag_bind(icon, "<Button-1>", lambda e, f=fn: f())

        # search box
        p.frame(20, 818, 322, 884, cut=10)
        p.rect(20, 818, 322, 838, fill=LINE)
        self.t(171, 828, "SEARCH GOOGLE", TEXT, 13, HUD_SEMI, "center")
        p.rect(32, 848, 310, 876, fill=FIELD, outline=LINE_HI)
        self.place(self.search_item, 40, 862, w=262)
        self.search.config(font=(UI, -self.u(14)))

        # ---- centre ----
        # video: a YouTube link you paste (or the last one NEBULA played)
        p.frame(340, 52, 556, 178, cut=10)
        self.vid_box = (346, 58, 550, 172)
        self.ids["vid"] = cv.create_image(self.X(346), self.Y(58), anchor="nw", tags="hud")
        self.t(448, 108, "NO VIDEO YET", MUTED, 11, HUD_SEMI, "center", key="vid_empty")
        self.t(448, 126, "PASTE A YOUTUBE LINK BELOW", MUTED, 10, HUD, "center", key="vid_empty2")
        self.t(354, 160, "", TEXT, 11, HUD_SEMI, key="vid_title", width=190)
        for key in ("vid", "vid_title"):
            self.clickable(self.ids[key], self.open_video, color=TEXT)
        p.rect(340, 188, 556, 212, fill=FIELD, outline=LINE_HI)
        self.t(348, 200, "\uE714", ACC_HI, 12, ICONS)
        self.place(self.video_item, 370, 200, w=180)
        self.video_entry.config(font=(UI, -self.u(12)))

        p.text(810, 96, "NEBULA", 92, ACC, spacing=8, stripes=True)
        p.line([(566, 96), (612, 96)], LINE_HI)
        p.line([(1008, 96), (1290, 96)], LINE_HI)
        self.t(810, 146, f"NEURAL EXECUTIVE BUTLER FOR UNIFIED LOCAL AUTOMATION  \u00b7  v{VERSION}", TEXT2, 12,
               HUD_SEMI, "center")

        core_x, core_y, core_size = 810, 470, 460
        p.ring(core_x, core_y, 262, 3, ACC, 196, 344)
        p.ticks(core_x, core_y, 268, 280, 74, ACC_DIM, 196, 344, major=10, lit=True, alpha=210)
        p.ring(core_x, core_y, 296, 1.5, LINE_HI, 150, 220, lit=False)
        p.ring(core_x, core_y, 296, 1.5, LINE_HI, 320, 390, lit=False)
        p.ring(core_x, core_y, 252, 10, ACC, 30, 70, alpha=200)
        p.ring(core_x, core_y, 252, 10, ACC, 110, 150, alpha=200)
        tx, ty = polar(core_x, core_y, 306, 255)
        self.t(tx, ty, "", TEXT, 30, HUD_COND, "center", key="arc_time", angle=15)

        # the "bow tie": three fan panels radiating from the core
        self.cores, self.bands = [], []
        p.sector(core_x, core_y, 300, 392, 190, 225)  # upper left: one radial bar per CPU core
        lx, ly = polar(core_x, core_y, 410, 207.5)
        self.t(lx, ly, "SYSTEM DIAGNOSTICS", ACC_HI, 13, HUD_SEMI, "center", angle=62.5)
        n = min(psutil.cpu_count() or 4, 24)
        step = 33 / n
        for i in range(n):
            a = 191 + step * (i + 0.5)
            p.radial(core_x, core_y, 306, 386, a, step * 0.55, FIELD)
            self.cores.append((cv.create_polygon(0, 0, 0, 0, fill=ACC, outline="", tags="hud"),
                               (core_x, core_y, 306, 80, a, step * 0.55)))

        def bands(a0, a1, rows, legend_x, legend_anchor):
            for j, (label, key) in enumerate(rows):
                r = 316 + j * 22
                p.ring(core_x, core_y, r, 14, FIELD, a0, a1, lit=False)
                arc = cv.create_arc(self.X(core_x - r), self.Y(core_y - r), self.X(core_x + r), self.Y(core_y + r),
                                    start=-a0, extent=0, style="arc", outline=ACC, width=self.u(14), tags="hud")
                self.bands.append((arc, a0, a1 - a0, key))
                y = 590 + j * 36
                self.t(legend_x, y - 8, label, TEXT2, 11, HUD_SEMI, legend_anchor)
                self.t(legend_x, y + 9, "", TEXT, 15, HUD_COND, legend_anchor, key="band_" + key)

        p.sector(core_x, core_y, 300, 372, 140, 172)  # lower left: memory
        lx, ly = polar(core_x, core_y, 388, 156)
        self.t(lx, ly, "MEMORY STATUS", ACC_HI, 13, HUD_SEMI, "center", angle=-66)
        bands(140, 172, (("MEMORY", "mem"), ("SWAP", "swap"), ("CPU", "cpu")), 336, "w")

        p.sector(core_x, core_y, 300, 372, 8, 40)  # lower right: drives
        lx, ly = polar(core_x, core_y, 388, 24)
        self.t(lx, ly, "DISK STATUS", ACC_HI, 13, HUD_SEMI, "center", angle=66)
        drive_rows = [(m.device.rstrip("\\")[:2] if os.name == "nt" else m.mountpoint[:8], "drive:" + m.mountpoint)
                      for m in psutil.disk_partitions(all=False) if "cdrom" not in m.opts][:3]
        bands(8, 40, drive_rows, 1196, "w")

        # right of the core: quick links with leader lines
        for i, (name, url) in enumerate(LINKS):
            y = 228 + i * 24
            p.line([(1052, y), (1090, y)], LINE_HI)
            p.ring(1276, y, 6, 1.5, ACC)
            p.disc(1276, y, 3, ACC_HI, lit=True)
            self.clickable(self.t(1098, y, name, TEXT2, 14, HUD_SEMI), lambda u=url: webbrowser.open(u))
        p.line([(1090, 220), (1090, 500)], LINE_HI)

        # command bar
        bar = [(420, 742), (1184, 742), (1200, 758), (1200, 798), (436, 798), (420, 782)]
        p.df.polygon([p.p(*q) for q in bar], fill=rgba(PANEL))
        p.line(bar + [bar[0]], ACC, 1.5, lit=True)
        self.place(self.cmd_item, 440, 770, w=520)
        self.cmd.config(font=(UI, -self.u(17)))
        for i, (label, fn, primary) in enumerate((("TALK", self.talk, True), ("SEND", self.send, False))):
            x1 = 1188 - i * 108
            x0 = x1 - 100
            if primary:
                p.rect(x0, 752, x1, 788, fill=ACC)
            else:
                p.rect(x0, 752, x1, 788, outline=ACC, width=1.5, lit=True)
            item = self.t((x0 + x1) / 2, 770, label, BG if primary else TEXT, 15, HUD_SEMI, "center")
            self.cv.tag_bind(item, "<Button-1>", lambda e, f=fn: f())

        # traffic lines
        for i, (label, key) in enumerate((("DOWNLOAD", "dl"), ("UPLOAD", "ul"))):
            y = 832 + i * 40
            p.line([(420, y + 10), (900, y + 10)], LINE_HI)
            p.line([(700, y - 8), (700, y + 10)], ACC, 1.5, lit=True)
            self.t(420, y, label, TEXT2, 12, HUD_SEMI)
            self.t(690, y, "", TEXT, 12, HUD, "e", key=key + "_rate")
            self.t(900, y, "", TEXT, 12, HUD, "e", key=key + "_total")

        # ---- right column ----
        p.ring(1500, 150, 64, 6, ACC)
        p.ring(1500, 150, 74, 1.5, ACC_DIM, 200, 340)
        p.ticks(1500, 150, 50, 54, 36, ACC_DIM)
        p.line([(1424, 150), (1436, 150)], ACC, 1.5, lit=True)
        self.t(1500, 152, "", TEXT, 40, HUD_COND, "center", key="temp")
        self.t(1418, 126, "", TEXT, 18, HUD_SEMI, "e", key="city")
        self.t(1418, 150, "", TEXT2, 13, HUD, "e", key="sky")
        self.t(1418, 172, "WEATHER", MUTED, 11, HUD_SEMI, "e")

        self.t(1890, 66, "NEBULA  SYSTEMS", ACC, 20, HUD_COND, "e")
        p.line([(1620, 80), (1900, 80)], ACC, 1.5, lit=True)
        p.frame(1620, 92, 1900, 214, cut=12)
        self.t(1760, 108, "SYSTEM", ACC_HI, 13, HUD_SEMI, "center")
        p.line([(1640, 122), (1880, 122)], LINE_HI)
        for i, (label, key) in enumerate((("CPU", "s_cpu"), ("MEMORY", "s_ram"), ("SWAP", "s_swap"))):
            y = 144 + i * 24
            self.t(1640, y, label, TEXT2, 12, HUD_SEMI)
            self.t(1880, y, "", TEXT, 13, HUD, "e", key=key)

        # comms / notes
        p.frame(1320, 236, 1900, 622)
        p.line([(1340, 272), (1880, 272)], LINE_HI)
        for key, label, x in (("tab_comms", "COMMS", 1340), ("tab_notes", "NOTES", 1420), ("tab_call", "CALL", 1494)):
            item = self.t(x, 254, label, ACC_HI if self.tab == key[4:] else TEXT2, 13, HUD_SEMI, key=key)
            self.cv.tag_bind(item, "<Button-1>", lambda e, k=key[4:]: self.show_tab(k))
            self.cv.tag_bind(item, "<Enter>", lambda e: self.cv.config(cursor="hand2"))
            self.cv.tag_bind(item, "<Leave>", lambda e: self.cv.config(cursor=""))
        self.clickable(self.t(1872, 254, "", TEXT2, 12, HUD_SEMI, "e", key="key"), lambda: self.show_setup())
        self.clickable(self.t(1760, 254, "", TEXT2, 12, HUD_SEMI, "e", key="voice"), self.toggle_voice)
        self.clickable(self.t(1666, 254, f"THEME: {self.theme.upper()}", TEXT2, 12, HUD_SEMI, "e"), self.next_theme)
        for item in (self.log_item, self.notes_item, self.call_item):
            self.place(item, 1340, 284, w=540, h=326)
        if self.gated:
            self.place(self.setup_item, 700, 550, w=520)
        else:
            self.place(self.setup_item, 1344, 290, w=520)
        self.style_text()

        # news
        p.frame(1320, 640, 1900, 884)
        self.t(1340, 658, "NEWS", ACC_HI, 13, HUD_SEMI)
        self.t(1880, 658, "GOOGLE NEWS", MUTED, 11, HUD_SEMI, "e")
        p.line([(1340, 674), (1880, 674)], LINE_HI)
        self.ids["news"] = []
        for i in range(5):
            item = self.t(1340, 698 + i * 38, "", TEXT, 14, HUD)
            self.ids["news"].append(item)
            self.clickable(item, lambda i=i: self.news and i < len(self.news) and webbrowser.open(self.news[i][1]),
                           color=TEXT)

        # bottom dock
        for i, (glyph, name, target) in enumerate(DOCK):
            x = 70 + 1780 * i / (len(DOCK) - 1)
            p.ring(x, 970, 56, 5, ACC)
            style = i % 3
            if style == 0:  # inner ring with three bright segments
                p.ring(x, 970, 44, 1.5, ACC_DIM)
                for a in (0, 120, 240):
                    p.ring(x, 970, 49, 4, ACC, a + 10, a + 70)
            elif style == 1:  # gear teeth all round
                p.ticks(x, 970, 60, 68, 30, ACC, width=3, lit=True)
                p.ring(x, 970, 42, 1.5, ACC_DIM)
            else:  # double ring with an outer arc
                p.ring(x, 970, 46, 3, ACC_DIM)
                p.ticks(x, 970, 62, 66, 24, ACC_DIM, 200, 340)
                p.ring(x, 970, 66, 2, ACC, 20, 160)
            icon = self.t(x, 970, glyph, ACC_HI, 34, ICONS, "center")
            label = self.t(x, 1046, name.upper(), MUTED, 11, HUD_SEMI, "center")
            hit = cv.create_oval(self.X(x - 56), self.Y(914), self.X(x + 56), self.Y(1026), outline="", fill="",
                                 tags="hud")
            for item in (hit, icon):
                self.cv.tag_bind(item, "<Button-1>", lambda e, t=target: self.launch(t))
                self.cv.tag_bind(item, "<Enter>", lambda e, a=icon, b=label: (
                    self.cv.itemconfig(a, fill=TEXT), self.cv.itemconfig(b, fill=ACC_HI), self.cv.config(cursor="hand2")))
                self.cv.tag_bind(item, "<Leave>", lambda e, a=icon, b=label: (
                    self.cv.itemconfig(a, fill=ACC_HI), self.cv.itemconfig(b, fill=MUTED), self.cv.config(cursor="")))

        # paint the background, then the core on top of its patch of it
        self.bg = p.render((self.X(core_x), self.Y(core_y)))
        self.bg_photo = ImageTk.PhotoImage(self.bg.convert("RGB"))
        cv.itemconfig(self.bg_item, image=self.bg_photo)
        cv.tag_lower(self.bg_item)
        size = self.u(core_size)
        x0, y0 = round(self.X(core_x) - size / 2), round(self.Y(core_y) - size / 2)
        self.core.build(size, self.bg.crop((x0, y0, x0 + size, y0 + size)), self.U)
        self.core.place(x0 + size / 2, y0 + size / 2)
        cv.tag_raise(self.ids["arc_time"])  # the slanted clock overlaps the core's square
        self.refresh()
        self.refresh_news()
        self.show_video()
        if self.gated:
            self.draw_gate()

    def draw_gate(self):
        """Cover the whole HUD until an API key works: the core, offline, above the key setup card."""
        cv = self.cv
        cv.create_rectangle(0, 0, cv.winfo_width(), cv.winfo_height(), fill=BG, outline="", tags=("hud", "gate"))
        self.setup.update_idletasks()
        cut, b = self.u(16), self.u(18)
        x0, y0 = self.X(700) - self.u(28), self.Y(550) - self.u(24)
        x1, y1 = self.X(1220) + self.u(28), self.Y(550) + self.setup.winfo_reqheight() + self.u(24)
        cv.create_polygon(x0, y0, x1 - cut, y0, x1, y0 + cut, x1, y1, x0, y1, fill=PANEL, outline=LINE_HI,
                          tags=("hud", "gate"))
        for pts in ((x0, y0 + b, x0, y0, x0 + b, y0), (x1 - b, y1, x1, y1, x1, y1 - b), (x1 - cut, y0, x1, y0 + cut)):
            cv.create_line(*pts, fill=ACC, width=self.u(2), tags=("hud", "gate"))
        cv.itemconfig(self.t(960, 480, "NEBULA", ACC_HI, 30, HUD_COND, "center"), tags=("hud", "gate"))
        cv.tag_raise("gate")
        cv.tag_bind("gate", "<Button-1>", lambda e: self.key_entry.focus())
        size = self.u(300)
        self.core.build(size, Image.new("RGBA", (size, size), rgba(BG)), self.U)
        self.core.place(self.X(960), self.Y(300))
        cv.itemconfig(self.core.label, text="OFFLINE")

    def set_gate(self, on):
        self.gated = on
        for item in (self.cmd_item, self.search_item, self.video_item):
            self.cv.itemconfig(item, state="hidden" if on else "normal")
        self.cv.delete("gate")
        self.layout()

    def style_text(self):
        f = lambda n, fam=UI: (fam, -self.u(n))
        self.log.config(font=f(15))
        self.notes.config(font=f(15))
        self.log.tag_config("nebula_name", foreground=ACC, font=f(13, HUD_SEMI), spacing1=self.u(14))
        self.log.tag_config("you_name", foreground=TEXT2, font=f(13, HUD_SEMI), spacing1=self.u(14))
        self.log.tag_config("text", spacing1=self.u(3), spacing2=self.u(2))
        self.log.tag_config("you_text", foreground=TEXT2, spacing1=self.u(3), spacing2=self.u(2))
        self.log.tag_config("info", foreground=MUTED, font=f(13, MONO), spacing1=self.u(3))
        self.log.tag_config("error", foreground=HOT, font=f(13), spacing1=self.u(3))
        for w, n, fam in ((self.setup_title, 18, HUD_SEMI), (self.setup_text, 14, UI), (self.key_entry, 15, UI),
                          (self.key_error, 13, UI), (self.connect_btn, 14, HUD_SEMI), (self.cancel_btn, 14, HUD_SEMI),
                          (self.get_key, 13, UI), (self.model_entry, 13, UI), (self.model_hint, 11, UI),
                          *((b, 12, HUD_SEMI) for b in self.prov_btns.values())):
            w.config(font=f(n, fam))
        self.setup_text.config(wraplength=self.u(500))
        self.style_themed()

    def dyn_ring(self, key, pct):
        """A ring that fills with pct, drawn over its patch of the background."""
        cx, cy, r, width = self.dyn[key]
        size = self.u(2 * r + 40)
        x0, y0 = round(self.X(cx) - size / 2), round(self.Y(cy) - size / 2)
        rr = r * self.U

        def draw(d, c, k):
            if pct > 0:
                d.arc(box(c, rr * k), -90, -90 + 360 * min(pct, 100) / 100, fill=rgba(ACC), width=max(1, round(width * self.U * k)))
        frame = self.bg.crop((x0, y0, x0 + size, y0 + size))
        frame.alpha_composite(layer(size, draw, blur=max(2, round(5 * self.U))))
        photo = ImageTk.PhotoImage(frame.convert("RGB"))
        old = self.ids.get("dyn_" + key)
        if old:
            self.cv.itemconfig(old, image=photo)
        else:
            self.ids["dyn_" + key] = self.cv.create_image(x0, y0, anchor="nw", image=photo, tags="hud")
            self.cv.tag_lower(self.ids["dyn_" + key])
            self.cv.tag_lower(self.bg_item)
        setattr(self, "photo_" + key, photo)

    # ----- live data -----

    def fetch_weather(self):
        while True:
            try:
                with urllib.request.urlopen("https://wttr.in/?format=%t|%C|%l", timeout=10) as r:
                    temp, sky, place = r.read().decode().strip().split("|")
                self.weather = (temp.replace("+", "").replace("C", "").replace("F", ""), sky.upper(),
                                place.split(",")[0].upper())
                self.root.after(0, self.refresh)
            except Exception:  # offline or the service is down: leave it empty
                pass
            time.sleep(1800)

    def fetch_news(self):
        while True:
            try:
                req = urllib.request.Request("https://news.google.com/rss", headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    root = ET.fromstring(r.read())
                self.news = [(i.findtext("title", "").rsplit(" - ", 1)[0], i.findtext("link", ""))
                             for i in root.iter("item")][:5]
                self.root.after(0, self.refresh_news)
            except Exception:  # offline: leave it empty
                pass
            time.sleep(1800)

    def video_hint(self, show):
        """'Paste a YouTube link' inside the empty link field."""
        if show and not self.video_entry.get():
            self.video_entry.insert(0, "Paste a YouTube link")
            self.video_entry.config(fg=MUTED)
            self.vph = True
        elif not show and self.vph:
            self.video_entry.delete(0, "end")
            self.video_entry.config(fg=TEXT)
            self.vph = False

    def set_video(self, link):
        """Show a YouTube video from a pasted link (or one NEBULA just played)."""
        found = YOUTUBE_ID.search(link or "")
        self.video_entry.delete(0, "end")
        self.vph = False
        if self.root.focus_get() is not self.video_entry:
            self.video_hint(True)
        if not found:
            self.write("error", "That doesn't look like a YouTube link")
            return
        save_config(video=found.group(1))
        threading.Thread(target=self.load_video, args=(found.group(1),), daemon=True).start()

    def load_video(self, vid):
        """Fetch the thumbnail and title off the UI thread."""
        try:
            with urllib.request.urlopen(f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg", timeout=10) as r:
                thumb = r.read()
        except OSError:
            thumb = None
        try:
            url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(f"https://youtu.be/{vid}")
            with urllib.request.urlopen(url, timeout=10) as r:
                title = json.loads(r.read()).get("title", "")
        except (OSError, ValueError):
            title = ""
        self.video = (vid, thumb, title)
        self.root.after(0, self.show_video)

    def show_video(self):
        if not self.video or "vid" not in self.ids:
            return
        vid, thumb, title = self.video
        x0, y0, x1, y1 = self.vid_box
        w, h = self.u(x1 - x0), self.u(y1 - y0)
        try:
            im = ImageOps.fit(Image.open(io.BytesIO(thumb)).convert("RGB"), (w, h)) if thumb else Image.new("RGB", (w, h), rgba(PANEL)[:3])
        except Exception:
            im = Image.new("RGB", (w, h), rgba(PANEL)[:3])
        im = im.convert("RGBA")
        shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(shade)
        for i in range(h // 2):  # darken the bottom so the title reads
            d.line([(0, h - i), (w, h - i)], fill=(0, 0, 0, round(190 * (1 - i / (h / 2)))))
        r = h * 0.17
        cx, cy = w / 2, h * 0.42
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(0, 0, 0, 150), outline=rgba(ACC), width=max(1, round(r / 10)))
        d.polygon([(cx - r * 0.35, cy - r * 0.5), (cx - r * 0.35, cy + r * 0.5), (cx + r * 0.55, cy)], fill=rgba(ACC_HI))
        self.vid_photo = ImageTk.PhotoImage(Image.alpha_composite(im, shade).convert("RGB"))
        self.cv.itemconfig(self.ids["vid"], image=self.vid_photo)
        for key in ("vid_empty", "vid_empty2"):
            self.cv.itemconfig(self.ids[key], state="hidden")
        self.cv.itemconfig(self.ids["vid_title"], text=title if len(title) <= 34 else title[:32].rstrip() + "\u2026")
        self.cv.tag_raise(self.ids["vid_title"])

    def open_video(self):
        if self.video:
            webbrowser.open(f"https://www.youtube.com/watch?v={self.video[0]}")

    def refresh_news(self):
        for i, item in enumerate(self.ids.get("news", [])):
            title = self.news[i][0] if i < len(self.news) else ""
            self.cv.itemconfig(item, text=title if len(title) <= 62 else title[:60].rstrip() + "…")

    def update_stats(self):
        now = psutil.net_io_counters()
        self.net_rate = (now.bytes_recv - self.net_last.bytes_recv, now.bytes_sent - self.net_last.bytes_sent)
        self.net_last = now
        if time.localtime().tm_mday != self.day:  # new day: redraw the calendar strip and date ring
            self.day = time.localtime().tm_mday
            self.layout()
        self.refresh()
        self.root.after(1000, self.update_stats)

    def refresh(self):
        if "clock" not in self.ids:
            return
        cv, ids, now = self.cv, self.ids, time.localtime()
        set_text = lambda key, txt: cv.itemconfig(ids[key], text=txt)
        set_text("weekday", time.strftime("%A", now).upper())
        set_text("clock", time.strftime("%H:%M:%S", now))
        set_text("arc_time", time.strftime("%H:%M", now))
        set_text("temp", self.weather[0])
        set_text("sky", self.weather[1])
        set_text("city", self.weather[2])
        set_text("voice", "VOICE ON" if self.voice_on.get() else "VOICE OFF")
        set_text("key", f"AI: {PROVIDERS[provider][0]}")

        cpu, mem, swap = psutil.cpu_percent(), psutil.virtual_memory(), psutil.swap_memory()
        set_text("s_cpu", f"{cpu:.0f}%")
        set_text("s_ram", f"{mem.percent:.0f}%")
        set_text("s_swap", f"{swap.percent:.0f}%")
        for (item, (cx, cy, r0, length, a, w)), pct in zip(self.cores, psutil.cpu_percent(percpu=True)):
            pts = radial_bar(cx, cy, r0, max(1, length * pct / 100), a, w)
            cv.coords(item, *[self.X(v) if i % 2 == 0 else self.Y(v) for i, v in enumerate(pts)])
        for arc, a0, span, key in self.bands:
            if key.startswith("drive:"):
                try:
                    du = psutil.disk_usage(key[6:])
                except OSError:
                    continue
                pct, label = du.percent, f"{du.percent:.0f}% USED"
            else:
                pct = {"mem": mem.percent, "swap": swap.percent, "cpu": cpu}[key]
                label = f"{pct:.0f}%"
            cv.itemconfig(arc, start=-(a0 + span * pct / 100), extent=max(0.1, span * pct / 100))
            set_text("band_" + key, label)

        for mount, total, free, bar, (x0, y0, x1, y1) in self.drives:
            try:
                du = psutil.disk_usage(mount)
            except OSError:
                continue
            cv.itemconfig(total, text=f"TOTAL {size_gb(du.total)}")
            cv.itemconfig(free, text=f"FREE {size_gb(du.free)}")
            cv.coords(bar, self.X(x0), self.Y(y0), self.X(x0 + (x1 - x0) * du.percent / 100), self.Y(y1))

        bat = psutil.sensors_battery()
        if bat:
            pct = bat.percent
            set_text("energy", f"{bat.percent:.0f}%")
            set_text("energy_sub", "CHARGING" if bat.power_plugged else "ON BATTERY")
        else:
            pct = 100
            set_text("energy", "AC")
            set_text("energy_sub", "PLUGGED IN")
        if getattr(self, "energy_pct", None) != pct or "dyn_energy" not in ids:
            self.energy_pct = pct
            self.dyn_ring("energy", pct)

        up = int(time.time() - psutil.boot_time())
        set_text("uptime", f"{up // 3600}H {up % 3600 // 60:02d}M")
        set_text("procs", str(len(psutil.pids())))
        set_text("up", rate(self.net_rate[1]))
        set_text("down", rate(self.net_rate[0]))
        set_text("dl_rate", rate(self.net_rate[0]))
        set_text("ul_rate", rate(self.net_rate[1]))
        set_text("dl_total", size_gb(self.net_last.bytes_recv) if self.net_last.bytes_recv >= 2**30
                 else f"{self.net_last.bytes_recv / 2**20:.0f} MB")
        set_text("ul_total", size_gb(self.net_last.bytes_sent) if self.net_last.bytes_sent >= 2**30
                 else f"{self.net_last.bytes_sent / 2**20:.0f} MB")

    # ----- actions -----

    def launch(self, target):
        if target == "call":
            self.show_tab("call")
            return
        try:
            open_item.call({"target": target})
        except Exception as e:
            self.write("error", f"Couldn't open {target}: {e}")

    def google(self):
        q = self.search.get().strip()
        if q:
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(q))
            self.search.delete(0, "end")

    def lock(self):
        try:
            ctypes.windll.user32.LockWorkStation()
        except Exception as e:
            self.write("error", f"Couldn't lock: {e}")

    def restart(self):
        if messagebox.askyesno("NEBULA", "Restart the computer now?", parent=self.root):
            subprocess.run(["shutdown", "/r", "/t", "0"])

    def shutdown(self):
        if messagebox.askyesno("NEBULA", "Shut down the computer now?", parent=self.root):
            subprocess.run(["shutdown", "/s", "/t", "0"])

    def save_notes_soon(self):
        if self.notes_job:
            self.root.after_cancel(self.notes_job)
        self.notes_job = self.root.after(800, self.save_notes)

    def save_notes(self):
        try:
            os.makedirs(os.path.dirname(NOTES), exist_ok=True)
            with open(NOTES, "w", encoding="utf-8") as f:
                f.write(self.notes.get("1.0", "end-1c"))
        except OSError as e:
            self.write("error", f"Couldn't save notes: {e}")

    def show_tab(self, tab):
        if self.cv.itemcget(self.setup_item, "state") == "normal":
            return
        self.tab = tab
        self.cv.itemconfig(self.log_item, state="normal" if tab == "comms" else "hidden")
        self.cv.itemconfig(self.notes_item, state="normal" if tab == "notes" else "hidden")
        self.cv.itemconfig(self.call_item, state="normal" if tab == "call" else "hidden")
        for key in ("comms", "notes", "call"):
            if "tab_" + key in self.ids:  # drawn once the first layout has run
                self.cv.itemconfig(self.ids["tab_" + key], fill=ACC_HI if key == tab else TEXT2)
        {"notes": self.notes, "call": self.call_to}.get(tab, self.cmd).focus()

    # ----- setup -----

    def show_setup(self, error=""):
        for item in (self.log_item, self.notes_item, self.call_item):
            self.cv.itemconfig(item, state="hidden")
        self.cv.itemconfig(self.setup_item, state="normal")
        self.pick_provider(provider)
        self.key_error.config(text=error, fg=HOT)
        if client and not self.gated:  # already connected: allow going back
            self.cancel_btn.pack(side="left", padx=(8, 0))
        else:
            self.cancel_btn.pack_forget()
        self.key_entry.focus()

    def pick_provider(self, prov):
        """Select Claude, ChatGPT or Gemini in the setup card, filling in any key saved for it."""
        self.setup_provider = prov
        for name, b in self.prov_btns.items():
            b.selected = name == prov
            self.style_button(b)
        cfg = load_config()
        self.key_entry.delete(0, "end")
        self.key_entry.insert(0, cfg.get(KEY_FIELD[prov], ""))
        self.model_entry.delete(0, "end")
        self.get_key.config(text=f"Get a {PROVIDERS[prov][0].capitalize().replace('gpt', 'GPT')} key")
        self.key_error.config(text="")

    def show_chat(self):
        self.cv.itemconfig(self.setup_item, state="hidden")
        self.tab = "notes"  # show_tab switches back to comms and resets the tab colors
        self.show_tab("comms")
        if not self.greeted:
            self.greeted = True
            self.run(lambda: f"NEBULA version {VERSION} online. All systems nominal. How may I help you, sir?")

    def start(self):
        prov, key, mdl = saved_ai()
        if key and mdl:
            connect_ai(prov, key, mdl, save=False)
            self.show_chat()
        else:
            self.set_gate(True)
            self.show_setup()

    def connect(self):
        prov, key, typed = self.setup_provider, self.key_entry.get().strip(), self.model_entry.get().strip()
        if not key:
            self.key_error.config(text="Paste a key first", fg=HOT)
            return
        self.key_error.config(text="Verifying\u2026", fg=MUTED)
        name = PROVIDERS[prov][0].capitalize()

        def work():
            error, chosen = "", None
            try:
                chosen = verify_ai(prov, key, typed)
            except AUTH_ERRORS:
                error = "That key was rejected. Check it and try again"
            except CONNECTION_ERRORS:
                error = f"Can't reach {name}. Check the internet connection"
            except STATUS_ERRORS as e:
                error = e.message
            except ValueError as e:
                error = str(e)

            def done():
                if error:
                    self.key_error.config(text=error, fg=HOT)
                    return
                switched = client is not None and not self.gated
                connect_ai(prov, key, chosen)
                if self.gated:
                    self.set_gate(False)
                self.show_chat()
                self.refresh()
                if switched:
                    self.write("info", f"Now running on {name} ({chosen}). Conversation restarted")
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ----- chat -----

    def placeholder_on(self):
        return self.ph

    def show_placeholder(self):
        if not self.cmd.get():
            self.cmd.insert(0, self.PLACEHOLDER)
            self.cmd.config(fg=MUTED)
            self.cmd.icursor(0)
            self.ph = True

    def clear_placeholder(self, e):
        if self.ph and e.char and e.char.isprintable():  # first real keystroke
            self.cmd.delete(0, "end")
            self.cmd.config(fg=TEXT)
            self.ph = False

    def toggle_voice(self):
        self.voice_on.set(not self.voice_on.get())
        self.refresh()

    def write(self, kind, text):
        """kind: nebula, you, info or error. Safe to call from any thread."""
        def do():
            self.log.config(state="normal")
            if kind in ("nebula", "you"):
                self.log.insert("end", "NEBULA\n" if kind == "nebula" else "YOU\n", kind + "_name")
                self.log.insert("end", text + "\n", "text" if kind == "nebula" else "you_text")
            else:
                self.log.insert("end", ("› " if kind == "info" else "") + text + "\n", kind)
            self.log.config(state="disabled")
            self.log.see("end")
        self.root.after(0, do)

    def set_status(self, text, active=False):
        self.root.after(0, self.core.set_state, text.lower())

    def send(self, text=None):
        if text is None:
            text = "" if self.placeholder_on() else self.cmd.get()
        text = text.strip()
        if not text or self.busy or not client or self.gated:
            return
        if not self.placeholder_on():
            self.cmd.delete(0, "end")
            self.show_placeholder()
        if self.tab != "comms":
            self.show_tab("comms")
        self.write("you", text)
        if text.lower() in ("exit", "quit", "goodbye", "goodbye nebula"):
            self.run(lambda: "Goodbye, sir.", then=self.root.destroy)
        else:
            self.run(lambda: ask(text, log=lambda s: self.write("info", s)))

    def talk(self):
        if self.busy or not client or self.gated:
            return
        self.busy = True

        def work():
            self.set_status("Listening")
            try:
                text = listen()
            except Exception as e:
                text = ""
                self.write("error", f"Microphone error: {e}")
            self.busy = False
            self.set_status("Idle")
            if text:
                self.root.after(0, self.send, text)
            else:
                self.write("info", "Didn't catch that")
        threading.Thread(target=work, daemon=True).start()

    def run(self, job, then=None):
        """Run job() off the UI thread, then show and speak its reply."""
        self.busy = True
        self.set_status("Thinking")

        def work():
            try:
                reply = job()
            except AUTH_ERRORS:
                reply = "That API key was rejected, sir. Please enter a valid one."
                self.root.after(0, lambda: (self.set_gate(True),
                                            self.show_setup("That key was rejected. Check it and try again")))
            except CONNECTION_ERRORS:
                reply = "I can't reach my servers, sir. Please check the internet connection."
            except STATUS_ERRORS as e:
                reply = f"The service returned an error, sir: {e.message}"
            self.write("nebula", reply)
            if self.voice_on.get():
                self.set_status("Speaking")
                try:
                    speak(reply)
                except Exception as e:  # no speakers / no internet: keep chatting in text
                    self.write("error", f"Voice unavailable: {e}")
            self.busy = False
            self.set_status("Idle")
            if then:
                self.root.after(0, then)
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()

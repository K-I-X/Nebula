"""ORION - Operational Response & Intelligence Network.
A voice + chat desktop assistant for Windows, powered by Claude.
"""
import asyncio
import base64
import ctypes
import io
import json
import os
import tempfile
import threading
import tkinter as tk
import webbrowser

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import anthropic
import pyautogui
from anthropic import beta_tool

VOICE = "en-GB-RyanNeural"  # calm British male voice from Microsoft Edge TTS
MODEL = "claude-opus-5-5"
SHOT_WIDTH = 1280  # screenshots are shrunk to this width before sending to Claude

SYSTEM = """You are ORION (Operational Response & Intelligence Network), a calm, witty,
impeccably polite British AI assistant running on the user's Windows PC. Address the user as "sir".
Your replies are spoken aloud, so keep them short and conversational: no markdown, no lists, no emoji.
You can see and control the screen with your tools. To act on the screen, take a screenshot first,
then click or type using coordinates from the most recent screenshot, and take another screenshot to
check the result. To place a phone call, use call_phone; Windows Phone Link dials through the user's
paired phone, and you may need to screenshot and click its Call button. Ask before anything destructive
(deleting files, sending messages or emails, purchases)."""

try:  # use real pixel coordinates on scaled (high-DPI) displays, or clicks land in the wrong place
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

scale = 1.0  # real screen pixels per screenshot pixel, set by take_screenshot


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
def call_phone(number: str) -> str:
    """Start a phone call through Windows Phone Link (needs a phone paired in the Phone Link app).

    Args:
        number: Phone number with country code, e.g. "+14155550123".
    """
    os.startfile("tel:" + "".join(c for c in number if c.isdigit() or c == "+"))
    return "Phone Link opened with the number. Take a screenshot to confirm or press Call if needed."


TOOLS = [take_screenshot, click, type_text, press_keys, scroll, open_item, call_phone]
BY_NAME = {t.name: t for t in TOOLS}

# plain-English lines shown in the chat while ORION works
DESCRIBE = {
    "take_screenshot": lambda a: "Looking at the screen",
    "click": lambda a: f"Clicking at {a.get('x')}, {a.get('y')}",
    "type_text": lambda a: f"Typing \u201c{a.get('text', '')[:40]}\u201d",
    "press_keys": lambda a: f"Pressing {a.get('keys')}",
    "scroll": lambda a: "Scrolling",
    "open_item": lambda a: f"Opening {a.get('target')}",
    "call_phone": lambda a: f"Calling {a.get('number')}",
}


# ---------- brain ----------

CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ORION", "config.json")
client = None
history = []  # shortcut: keeps every screenshot forever; restart the app if long chats get slow/costly


def load_key():
    try:
        with open(CONFIG) as f:
            return json.load(f)["api_key"]
    except (OSError, ValueError, KeyError):
        return os.environ.get("ANTHROPIC_API_KEY")


def set_key(key: str, save: bool = True) -> None:
    global client
    if save:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump({"api_key": key}, f)
    client = anthropic.Anthropic(api_key=key)


def ask(text: str, log=print) -> str:
    history.append({"role": "user", "content": text})
    while True:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            tools=[t.to_dict() for t in TOOLS],
            messages=history,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if a request is declined, the API retries it on a fallback model
        )
        history.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "refusal":
            return "I'm afraid I can't help with that one, sir."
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
    path = os.path.join(tempfile.gettempdir(), "orion_reply.mp3")
    pygame.mixer.init()
    pygame.mixer.music.unload()  # release the previous file so it can be overwritten
    asyncio.run(edge_tts.Communicate(text, VOICE, rate="+5%", pitch="-4Hz").save(path))
    pygame.mixer.music.load(path)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        pygame.time.wait(50)


# ---------- window ----------

# Night-observatory palette: near-black ink greys, one brass accent
DEEP, CARD, RAISED, RAISED_HOVER = "#0b0d12", "#11141b", "#1a1e27", "#232834"
HAIR = "#242833"  # primary text at ~8% over the card
TEXT, TEXT2, MUTED, DIM = "#eceef3", "#a3a9b8", "#7a8296", "#363b47"
BRASS, BRASS_HOVER, ERROR = "#d4a65a", "#e0b76f", "#e5484d"
UI, UI_SEMI, MONO, ICONS = "Segoe UI", "Segoe UI Semibold", "Consolas", "Segoe MDL2 Assets"
MIC = ""  # microphone glyph in Windows' own icon font


def button(parent, text, command, primary=False, icon=None):
    """Flat button: brass for the one primary action, raised grey with a hairline for the rest."""
    bg, hover, fg = (BRASS, BRASS_HOVER, DEEP) if primary else (RAISED, RAISED_HOVER, TEXT)
    box = tk.Frame(parent, bg=bg, cursor="hand2", highlightthickness=0 if primary else 1,
                   highlightbackground=HAIR, padx=16, pady=8)
    parts = [box]
    if icon:
        parts.append(tk.Label(box, text=icon, font=(ICONS, 11), bg=bg, fg=fg))
        parts[-1].pack(side="left", padx=(0, 8))
    parts.append(tk.Label(box, text=text, font=(UI_SEMI, 10), bg=bg, fg=fg))
    parts[-1].pack(side="left")
    for w in parts:
        w.bind("<Button-1>", lambda e: command())
        w.bind("<Enter>", lambda e: [p.config(bg=hover) for p in parts])
        w.bind("<Leave>", lambda e: [p.config(bg=bg) for p in parts])
    box.label = parts[-1]
    return box


def field(parent, **kw):
    return tk.Entry(parent, bg=RAISED, fg=TEXT, insertbackground=TEXT, bd=0, font=(UI, 11),
                    highlightthickness=1, highlightbackground=HAIR, highlightcolor=BRASS, **kw)


class App:
    PLACEHOLDER = "Message ORION"

    def __init__(self, root: tk.Tk):
        self.root, self.busy, self.greeted = root, False, False
        root.title("ORION")
        root.geometry("560x680")
        root.minsize(420, 480)
        root.configure(bg=DEEP)

        # header: name on the left; Orion's Belt status and the API key link on the right
        head = tk.Frame(root, bg=DEEP)
        head.pack(fill="x", padx=16, pady=(16, 12))
        tk.Label(head, text="ORION", font=(UI_SEMI, 13), bg=DEEP, fg=TEXT).pack(side="left")
        key_link = tk.Label(head, text="API key", font=(UI, 9), bg=DEEP, fg=TEXT2, cursor="hand2")
        key_link.pack(side="right")
        key_link.bind("<Button-1>", lambda e: self.show_setup())
        self.status = tk.Label(head, text="Idle", font=(UI, 9), bg=DEEP, fg=MUTED)
        self.status.pack(side="right", padx=(0, 16))
        self.belt = tk.Canvas(head, width=24, height=12, bg=DEEP, highlightthickness=0)
        self.belt.pack(side="right", padx=(0, 8))
        # three stars on a slight tilt, like the real belt
        self.stars = [self.belt.create_oval(x - 2.5, y - 2.5, x + 2.5, y + 2.5, fill=DIM, outline="")
                      for x, y in ((4, 8), (12, 6), (20, 4))]

        self.body = tk.Frame(root, bg=DEEP)
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.chat_view = self.build_chat(self.body)
        self.setup_view = self.build_setup(self.body)
        root.bind("<Control-space>", lambda e: self.talk())
        root.after(100, self.start)

    # ----- views -----

    def build_chat(self, parent):
        view = tk.Frame(parent, bg=DEEP)
        self.log = tk.Text(view, wrap="word", bg=CARD, fg=TEXT, bd=0, padx=16, pady=4, font=(UI, 11),
                           state="disabled", highlightthickness=1, highlightbackground=HAIR,
                           highlightcolor=HAIR, cursor="arrow")
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("orion_name", foreground=BRASS, font=(UI_SEMI, 9), spacing1=16)
        self.log.tag_config("you_name", foreground=MUTED, font=(UI_SEMI, 9), spacing1=16)
        self.log.tag_config("text", spacing1=4, spacing2=2)
        self.log.tag_config("you_text", foreground=TEXT2, spacing1=4, spacing2=2)
        self.log.tag_config("info", foreground=MUTED, font=(MONO, 9), spacing1=4)
        self.log.tag_config("error", foreground=ERROR, font=(UI, 9), spacing1=4)

        bar = tk.Frame(view, bg=DEEP)
        bar.pack(fill="x", pady=(12, 0))
        self.entry = field(bar)
        self.entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.send())
        self.entry.bind("<FocusIn>", lambda e: self.placeholder(False))
        self.entry.bind("<FocusOut>", lambda e: self.placeholder(True))
        self.placeholder(True)
        button(bar, "Send", self.send).pack(side="left", fill="y", padx=(0, 8))
        button(bar, "Talk", self.talk, primary=True, icon=MIC).pack(side="left", fill="y")

        self.voice_on = tk.BooleanVar(value=True)
        tk.Checkbutton(view, text="Speak replies", variable=self.voice_on, font=(UI, 9), bg=DEEP, fg=TEXT2,
                       selectcolor=RAISED, activebackground=DEEP, activeforeground=TEXT, bd=0,
                       highlightthickness=0).pack(anchor="w", pady=(8, 0))
        return view

    def build_setup(self, parent):
        view = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=HAIR)
        inner = tk.Frame(view, bg=CARD)
        inner.pack(fill="x", padx=24, pady=(0, 48), expand=True)  # sits a little above the middle
        tk.Label(inner, text="Connect ORION to Claude", font=(UI_SEMI, 14), bg=CARD, fg=TEXT,
                 anchor="w").pack(fill="x")
        tk.Label(inner, text="Paste your Anthropic API key. It is saved only on this PC.", font=(UI, 10),
                 bg=CARD, fg=TEXT2, anchor="w", justify="left", wraplength=440).pack(fill="x", pady=(4, 20))
        self.key_entry = field(inner, show="•")
        self.key_entry.pack(fill="x", ipady=8)
        self.key_entry.bind("<Return>", lambda e: self.connect())
        self.key_error = tk.Label(inner, text="", font=(UI, 9), bg=CARD, fg=ERROR, anchor="w")
        self.key_error.pack(fill="x", pady=(4, 12))
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x")
        self.connect_btn = button(row, "Connect", self.connect, primary=True)
        self.connect_btn.pack(side="left")
        self.cancel_btn = button(row, "Cancel", self.show_chat)
        link = tk.Label(row, text="Get a key at console.anthropic.com", font=(UI, 9), bg=CARD, fg=TEXT2,
                        cursor="hand2")
        link.pack(side="right")
        link.bind("<Button-1>", lambda e: webbrowser.open("https://console.anthropic.com/settings/keys"))
        return view

    def show_setup(self, error=""):
        self.chat_view.pack_forget()
        self.setup_view.pack(fill="both", expand=True)
        self.key_entry.delete(0, "end")
        self.key_error.config(text=error)
        if client:  # already connected: allow going back
            self.cancel_btn.pack(side="left", padx=(8, 0))
        else:
            self.cancel_btn.pack_forget()
        self.key_entry.focus()

    def show_chat(self):
        self.setup_view.pack_forget()
        self.chat_view.pack(fill="both", expand=True)
        self.entry.focus()
        if not self.greeted:
            self.greeted = True
            self.run(lambda: "ORION online. How may I help you, sir?")

    def start(self):
        key = load_key()
        if key:
            set_key(key, save=False)
            self.show_chat()
        else:
            self.show_setup()

    def connect(self):
        key = self.key_entry.get().strip()
        if not key:
            self.key_error.config(text="Paste a key first")
            return
        self.key_error.config(text="")
        self.connect_btn.label.config(text="Checking…")

        def work():
            error = ""
            try:
                anthropic.Anthropic(api_key=key).models.list(limit=1)  # cheap call that proves the key works
            except anthropic.AuthenticationError:
                error = "That key was rejected. Check it and try again"
            except anthropic.APIConnectionError:
                error = "Can't reach Anthropic. Check the internet connection"
            except anthropic.APIStatusError as e:
                error = e.message

            def done():
                self.connect_btn.label.config(text="Connect")
                if error:
                    self.key_error.config(text=error)
                else:
                    set_key(key)
                    self.show_chat()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ----- chat -----

    def placeholder(self, show):
        if show and not self.entry.get():
            self.entry.insert(0, self.PLACEHOLDER)
            self.entry.config(fg=MUTED)
        elif not show and self.entry.cget("fg") == MUTED:
            self.entry.delete(0, "end")
            self.entry.config(fg=TEXT)

    def write(self, kind, text):
        """kind: orion, you, info or error. Safe to call from any thread."""
        def do():
            self.log.config(state="normal")
            if kind in ("orion", "you"):
                self.log.insert("end", "ORION\n" if kind == "orion" else "You\n", kind + "_name")
                self.log.insert("end", text + "\n", "text" if kind == "orion" else "you_text")
            else:
                self.log.insert("end", text + "\n", kind)
            self.log.config(state="disabled")
            self.log.see("end")
        self.root.after(0, do)

    def set_status(self, text, active=False):
        def do():
            self.status.config(text=text, fg=TEXT2 if active else MUTED)
            for s in self.stars:
                self.belt.itemconfig(s, fill=BRASS if active else DIM)
        self.root.after(0, do)

    def send(self, text=None):
        if text is None:
            text = "" if self.entry.cget("fg") == MUTED else self.entry.get()
        text = text.strip()
        if not text or self.busy:
            return
        self.entry.delete(0, "end")
        self.write("you", text)
        if text.lower() in ("exit", "quit", "goodbye", "goodbye orion"):
            self.run(lambda: "Goodbye, sir.", then=self.root.destroy)
        else:
            self.run(lambda: ask(text, log=lambda s: self.write("info", s)))

    def talk(self):
        if self.busy or not client:
            return
        self.busy = True

        def work():
            self.set_status("Listening", active=True)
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
        self.set_status("Thinking", active=True)

        def work():
            try:
                reply = job()
            except anthropic.AuthenticationError:
                reply = "That API key was rejected, sir. Please enter a valid one."
                self.root.after(0, self.show_setup, "That key was rejected. Check it and try again")
            except anthropic.APIConnectionError:
                reply = "I can't reach my servers, sir. Please check the internet connection."
            except anthropic.APIStatusError as e:
                reply = f"The service returned an error, sir: {e.message}"
            self.write("orion", reply)
            if self.voice_on.get():
                self.set_status("Speaking", active=True)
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

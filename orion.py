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
from tkinter import simpledialog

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


def set_key(key: str) -> None:
    global client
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
            log(f"{c.name} {json.dumps(c.input)[:80] if c.input else ''}")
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

BG, PANEL, FG, ACCENT, DIM = "#0a0f1a", "#121a2b", "#d6e9ff", "#3fb6ff", "#6b7c99"


class App:
    def __init__(self, root: tk.Tk):
        self.root, self.busy = root, False
        root.title("ORION")
        root.geometry("560x680")
        root.minsize(400, 400)
        root.configure(bg=BG)

        tk.Label(root, text="O R I O N", bg=BG, fg=ACCENT, font=("Segoe UI Light", 22)).pack(pady=(14, 0))
        self.status = tk.Label(root, text="Online", bg=BG, fg=DIM, font=("Segoe UI", 9))
        self.status.pack()

        self.log = tk.Text(root, wrap="word", bg=PANEL, fg=FG, bd=0, padx=14, pady=12,
                           font=("Segoe UI", 11), state="disabled", highlightthickness=0)
        self.log.pack(fill="both", expand=True, padx=14, pady=10)
        self.log.tag_config("orion", foreground=ACCENT)
        self.log.tag_config("info", foreground=DIM, font=("Consolas", 9))

        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 14))
        self.entry = tk.Entry(bar, bg=PANEL, fg=FG, insertbackground=FG, bd=0, font=("Segoe UI", 12))
        self.entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.send())
        self.entry.focus()
        btn = dict(bg=ACCENT, fg=BG, activebackground=FG, bd=0, font=("Segoe UI Semibold", 11), padx=14, cursor="hand2")
        tk.Button(bar, text="Send", command=self.send, **btn).pack(side="left", fill="y", padx=(0, 6))
        tk.Button(bar, text="🎤 Talk", command=self.talk, **btn).pack(side="left", fill="y")
        self.voice_on = tk.BooleanVar(value=True)
        tk.Checkbutton(root, text="Speak replies", variable=self.voice_on, bg=BG, fg=DIM, selectcolor=PANEL,
                       activebackground=BG, activeforeground=FG).pack(anchor="w", padx=14, pady=(0, 8))

        root.after(100, self.start)

    # thread-safe UI helpers
    def write(self, who, text, tag=""):
        def do():
            self.log.config(state="normal")
            self.log.insert("end", f"{who}  " if who else "", tag)
            self.log.insert("end", text + "\n\n", tag if not who else "")
            self.log.config(state="disabled")
            self.log.see("end")
        self.root.after(0, do)

    def set_status(self, text):
        self.root.after(0, lambda: self.status.config(text=text))

    def ask_key(self):
        key = simpledialog.askstring("ORION setup", "Paste your Claude API key\n(get one at console.anthropic.com):",
                                     parent=self.root, show="•")
        if not key:
            self.root.destroy()
            return False
        set_key(key.strip())
        return True

    def start(self):
        key = load_key()
        if key:
            set_key(key)
        elif not self.ask_key():
            return
        self.run(lambda: "ORION online. How may I help you, sir?")

    def send(self, text=None):
        text = (text or self.entry.get()).strip()
        if not text or self.busy:
            return
        self.entry.delete(0, "end")
        self.write("You", text)
        if text.lower() in ("exit", "quit", "goodbye", "goodbye orion"):
            self.run(lambda: "Goodbye, sir.", then=self.root.destroy)
        else:
            self.run(lambda: ask(text, log=lambda s: self.write("", "⚙ " + s, "info")))

    def talk(self):
        if self.busy:
            return
        self.busy = True

        def work():
            self.set_status("Listening…")
            try:
                text = listen()
            except Exception as e:
                text = ""
                self.write("", f"Microphone error: {e}", "info")
            self.busy = False
            self.set_status("Online")
            if text:
                self.root.after(0, self.send, text)
            else:
                self.write("", "Didn't catch that.", "info")
        threading.Thread(target=work, daemon=True).start()

    def run(self, job, then=None):
        """Run job() off the UI thread, then show and speak its reply."""
        self.busy = True
        self.set_status("Thinking…")

        def work():
            try:
                reply = job()
            except anthropic.AuthenticationError:
                reply = "That API key was rejected, sir. Please enter a valid one."
                self.root.after(0, self.ask_key)
            except anthropic.APIConnectionError:
                reply = "I can't reach my servers, sir. Please check the internet connection."
            except anthropic.APIStatusError as e:
                reply = f"The service returned an error, sir: {e.message}"
            self.write("ORION", reply, "orion")
            if self.voice_on.get():
                self.set_status("Speaking…")
                try:
                    speak(reply)
                except Exception as e:  # no speakers / no internet: keep chatting in text
                    self.write("", f"Voice unavailable: {e}", "info")
            self.busy = False
            self.set_status("Online")
            if then:
                self.root.after(0, then)
        threading.Thread(target=work, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()

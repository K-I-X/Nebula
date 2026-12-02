"""ORION - Operational Response & Intelligence Network.
A voice + chat desktop assistant for Windows, powered by Claude.
"""
import asyncio
import base64
import ctypes
import io
import json
import math
import os
import time
import urllib.request
from collections import deque
import tempfile
import threading
import tkinter as tk
import webbrowser

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import anthropic
import pyautogui
from anthropic import beta_tool
import psutil
from PIL import Image, ImageDraw, ImageFilter, ImageTk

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


# ---------- window: HUD ----------

BG, PANEL, FIELD = "#02060b", "#04101a", "#071a28"
LINE, LINE_HI, GRID = "#0c3447", "#155f80", "#061722"
CYAN, CYAN_DIM, CYAN_SOFT = "#1cc8ff", "#0b7aa3", "#9be6ff"
TEXT, TEXT2, MUTED = "#e2f6ff", "#86bdd3", "#4f7a8e"
HOT = "#ff7a45"  # errors
HUD, HUD_SEMI, HUD_LIGHT = "Bahnschrift", "Bahnschrift SemiBold", "Bahnschrift Light"  # built into Windows 10/11
UI, MONO, ICONS = "Segoe UI", "Consolas", "Segoe MDL2 Assets"

# quick-launch row: (glyph in Windows' icon font, label, what to open)
APPS = [("\uE774", "WEB", "https://www.google.com"), ("\uE714", "YOUTUBE", "https://www.youtube.com"),
        ("\uE8D6", "MUSIC", "spotify"), ("\uE8B7", "FILES", "explorer"),
        ("\uE717", "PHONE", "Phone Link"), ("\uE713", "SETTINGS", "ms-settings:")]

S = 1.0  # display scale (1.5 on a 150% screen), set when the window opens


def px(n):
    return round(n * S)


def rgba(color, a=255):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) + (a,)


def glow(img, radius):
    """Soft holographic glow: the image over two blurred copies of itself."""
    g = img.filter(ImageFilter.GaussianBlur(radius))
    return Image.alpha_composite(Image.alpha_composite(g, g), img)


def layer(size, draw, blur=0):
    """Anti-aliased RGBA layer; draw(d, center, k) works at 2x and is scaled down."""
    k = 2
    img = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    draw(ImageDraw.Draw(img), size * k / 2, k)
    img = img.resize((size, size), Image.LANCZOS)
    return glow(img, blur) if blur else img


def box(c, r):
    return (c - r, c - r, c + r, c + r)


def gauge_image(size, pct):
    def draw(d, c, k):
        d.arc(box(c, c * 0.86), 0, 360, fill=rgba(LINE), width=round(5 * k * S))
        if pct > 0:
            d.arc(box(c, c * 0.86), -90, -90 + 360 * pct / 100, fill=rgba(CYAN), width=round(5 * k * S))
        for i in range(60):
            a = math.radians(i * 6)
            d.line([(c + math.cos(a) * c * 0.98, c + math.sin(a) * c * 0.98),
                    (c + math.cos(a) * c * 0.94, c + math.sin(a) * c * 0.94)], fill=rgba(CYAN_DIM, 160), width=k)
    return ImageTk.PhotoImage(layer(size, draw))


def make_icon(size=256):
    """App icon: a glowing ring around Orion's three belt stars on a dark tile."""
    k = 4
    n = size * k
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n - 1, n - 1), round(n * 0.22), fill=rgba(PANEL))
    d.arc(box(n / 2, n * 0.36), 0, 360, fill=rgba(CYAN), width=round(n * 0.05))
    r = n * 0.055
    for cx, cy in ((0.36, 0.58), (0.5, 0.5), (0.64, 0.42)):
        d.ellipse((cx * n - r, cy * n - r, cx * n + r, cy * n + r), fill=rgba(CYAN_SOFT))
    return img.resize((size, size), Image.LANCZOS)


def dark_title_bar(root):
    """Dark Windows title bar in the page color, instead of the default white one."""
    try:
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        for attr, value in ((20, 1), (35, 0x000B0602)):  # dark mode; caption color BG as 0x00BBGGRR
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:  # not Windows, or Windows 10 without caption colors
        pass


class Core:
    """The animated ring core in the middle. Spins faster while ORION listens, thinks or speaks."""
    SPEED = {"idle": 1.0, "listening": 1.0, "thinking": 2.0, "speaking": 0.8}  # per frame; idle runs at 10 fps

    def __init__(self, canvas):
        self.cv, self.state, self.t, self.size = canvas, "idle", 0.0, 0
        self.item = canvas.create_image(0, 0)
        self.label = canvas.create_text(0, 0, text="IDLE", fill=CYAN, font=(HUD_SEMI, 10))

    def build(self, size, rings):
        """rings: radii of the faint background rings, so the core blends into them seamlessly."""
        self.size = size
        self.bg = Image.new("RGBA", (size, size), rgba(BG))
        d, c = ImageDraw.Draw(self.bg), size / 2
        for r in rings:
            d.ellipse(box(c, r), outline=rgba(GRID))
        d.line([(0, c), (size, c)], fill=rgba(GRID))
        d.line([(c, 0), (c, size)], fill=rgba(GRID))
        self.photo = ImageTk.PhotoImage("RGB", (size, size))
        self.cv.itemconfig(self.item, image=self.photo)

        def ticks(d, c, k):
            for i in range(120):
                a = math.radians(i * 3)
                inner = 0.88 if i % 10 == 0 else 0.92
                d.line([(c + math.cos(a) * c * 0.97, c + math.sin(a) * c * 0.97),
                        (c + math.cos(a) * c * inner, c + math.sin(a) * c * inner)],
                       fill=rgba(CYAN_DIM, 220 if i % 10 == 0 else 140), width=k * (2 if i % 10 == 0 else 1))

        def segments(d, c, k):
            for a0, a1 in ((0, 52), (64, 140), (152, 170), (196, 292), (306, 346)):
                d.arc(box(c, c * 0.83), a0, a1, fill=rgba(CYAN, 230), width=round(c * 0.035))

        def dashes(d, c, k):
            for i in range(90):
                d.arc(box(c, c * 0.73), i * 4, i * 4 + 1.6, fill=rgba(CYAN_DIM, 200), width=round(c * 0.012))
            for a0, a1 in ((10, 40), (130, 150), (250, 262)):
                d.arc(box(c, c * 0.68), a0, a1, fill=rgba(CYAN_SOFT), width=round(c * 0.018))

        def reactor(alpha):
            def draw(d, c, k):
                for i in range(12):
                    d.arc(box(c, c * 0.55), i * 30 + 3, i * 30 + 27, fill=rgba(CYAN, alpha), width=round(c * 0.07))
            return draw

        def center(d, c, k):
            d.ellipse(box(c, c * 0.42), fill=(2, 10, 18, 235), outline=rgba(LINE_HI), width=k)
            d.arc(box(c, c * 0.36), 0, 360, fill=rgba(CYAN_DIM, 120), width=k)
            for dx, dy in ((-0.12, 0.05), (0, 0), (0.12, -0.05)):  # Orion's Belt
                x, y = c + dx * c, c + dy * c - c * 0.06
                d.ellipse((x - c * 0.028, y - c * 0.028, x + c * 0.028, y + c * 0.028), fill=rgba("#e9fbff"))

        blur = px(4)
        self.layers = [(layer(size, ticks), 0.4), (layer(size, segments, blur), -1.2), (layer(size, dashes, blur), 2.2)]
        self.reactor = [layer(size, reactor(a), blur) for a in (110, 170, 255)]
        self.center = layer(size, center)

    def place(self, x, y):
        self.cv.coords(self.item, x, y)
        self.cv.coords(self.label, x, y + self.size * 0.1)

    def set_state(self, state):
        self.state = state if state in self.SPEED else "idle"
        self.cv.itemconfig(self.label, text=self.state.upper())

    def tick(self):
        if self.size:
            sp = self.SPEED[self.state]
            self.t += sp
            frame = self.bg.copy()
            for img, speed in self.layers:
                frame.alpha_composite(img.rotate(self.t * speed % 360, resample=Image.BILINEAR))
            if self.state == "speaking":
                level = 1 + round(math.sin(self.t * 0.35))  # pulses like a voice
            else:
                level = 2 if self.state != "idle" else 1
            frame.alpha_composite(self.reactor[level].rotate(-self.t * 0.6 % 360, resample=Image.BILINEAR))
            frame.alpha_composite(self.center)
            self.photo.paste(frame.convert("RGB"))  # opaque frames are ~40x faster for Tk than transparent ones
        self.cv.after(100 if self.state == "idle" else 40, self.tick)  # idle: slow and light on the CPU


class App:
    PLACEHOLDER = "Speak or type a command"

    def __init__(self, root: tk.Tk):
        global S
        S = root.winfo_fpixels("1i") / 96
        self.root, self.busy, self.greeted = root, False, False
        self.voice_on = tk.BooleanVar(value=True)
        self.weather = ("", "")
        self.net_last = psutil.net_io_counters()
        self.net_hist = deque([0.0] * 60, maxlen=60)
        root.title("ORION")
        root.geometry(f"{px(1280)}x{px(800)}")
        root.minsize(px(1100), px(700))
        root.configure(bg=BG)
        try:
            root.state("zoomed")  # start maximized on Windows
        except tk.TclError:
            pass
        self.icons = [ImageTk.PhotoImage(make_icon(n)) for n in (64, 32, 16)]
        root.iconphoto(True, *self.icons)
        dark_title_bar(root)

        self.cv = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.core = Core(self.cv)
        self.build_widgets()
        self.cv.bind("<Configure>", lambda e: self.schedule_layout())
        self.layout_job = None
        root.bind("<Control-space>", lambda e: self.talk())
        root.after(100, self.start)
        root.after(200, self.core.tick)
        root.after(300, self.update_stats)
        threading.Thread(target=self.fetch_weather, daemon=True).start()

    # ----- widgets that live on top of the canvas -----

    def build_widgets(self):
        self.log = tk.Text(self.cv, wrap="word", bg=PANEL, fg=TEXT, bd=0, padx=0, pady=0, font=(UI, 10),
                           state="disabled", highlightthickness=0, cursor="arrow", takefocus=0)
        self.log.tag_config("orion_name", foreground=CYAN, font=(HUD_SEMI, 9), spacing1=px(16))
        self.log.tag_config("you_name", foreground=TEXT2, font=(HUD_SEMI, 9), spacing1=px(16))
        self.log.tag_config("text", spacing1=px(4), spacing2=px(2))
        self.log.tag_config("you_text", foreground=TEXT2, spacing1=px(4), spacing2=px(2))
        self.log.tag_config("info", foreground=MUTED, font=(MONO, 9), spacing1=px(4))
        self.log.tag_config("error", foreground=HOT, font=(UI, 9), spacing1=px(4))
        self.log_item = self.cv.create_window(0, 0, window=self.log, anchor="nw")

        self.entry = tk.Entry(self.cv, bg=PANEL, fg=TEXT, insertbackground=CYAN, bd=0, font=(UI, 11),
                              highlightthickness=0)
        self.entry.bind("<Return>", lambda e: self.send())
        self.entry.bind("<Key>", self.clear_placeholder)
        self.entry.bind("<FocusOut>", lambda e: self.show_placeholder())
        self.entry_item = self.cv.create_window(0, 0, window=self.entry, anchor="w")
        self.show_placeholder()

        # API key setup, shown in the comms panel until ORION is connected
        self.setup = tk.Frame(self.cv, bg=PANEL)
        tk.Label(self.setup, text="AUTHORIZATION REQUIRED", font=(HUD_SEMI, 12), bg=PANEL, fg=CYAN,
                 anchor="w").pack(fill="x")
        tk.Label(self.setup, text="Paste your Anthropic API key to bring ORION online. It is saved only on this PC.",
                 font=(UI, 10), bg=PANEL, fg=TEXT2, anchor="w", justify="left",
                 wraplength=px(330)).pack(fill="x", pady=(px(8), px(16)))
        self.key_entry = tk.Entry(self.setup, show="\u2022", bg=FIELD, fg=TEXT, insertbackground=CYAN, bd=0,
                                  font=(UI, 11), highlightthickness=1, highlightbackground=LINE, highlightcolor=CYAN)
        self.key_entry.pack(fill="x", ipady=px(8))
        self.key_entry.bind("<Return>", lambda e: self.connect())
        self.key_error = tk.Label(self.setup, text="", font=(UI, 9), bg=PANEL, fg=HOT, anchor="w")
        self.key_error.pack(fill="x", pady=(px(4), px(12)))
        row = tk.Frame(self.setup, bg=PANEL)
        row.pack(fill="x")
        self.flat_button(row, "CONNECT", self.connect, primary=True).pack(side="left")
        self.cancel_btn = self.flat_button(row, "CANCEL", self.show_chat)
        get = tk.Label(self.setup, text="Get a key at console.anthropic.com", font=(UI, 9), bg=PANEL, fg=TEXT2,
                       cursor="hand2")
        get.pack(anchor="w", pady=(px(16), 0))
        get.bind("<Button-1>", lambda e: webbrowser.open("https://console.anthropic.com/settings/keys"))
        self.setup_item = self.cv.create_window(0, 0, window=self.setup, anchor="nw", state="hidden")

        self.launch_imgs = None

    def flat_button(self, parent, text, command, primary=False):
        bg, fg, hover = (CYAN, BG, CYAN_SOFT) if primary else (FIELD, TEXT, LINE)
        b = tk.Label(parent, text=text, font=(HUD_SEMI, 10), bg=bg, fg=fg, padx=px(16), pady=px(8), cursor="hand2",
                     takefocus=1, highlightthickness=1, highlightbackground=bg, highlightcolor=TEXT)
        for ev in ("<Button-1>", "<Return>", "<space>"):
            b.bind(ev, lambda e: command())
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        return b

    # ----- drawing -----

    def schedule_layout(self):
        if self.layout_job:
            self.root.after_cancel(self.layout_job)
        self.layout_job = self.root.after(60, self.layout)

    def panel(self, x, y, w, h, title, links=()):
        cut, b = px(16), px(12)
        self.cv.create_polygon(x, y, x + w - cut, y, x + w, y + cut, x + w, y + h, x, y + h,
                               fill=PANEL, outline=LINE, tags="static")
        for cx, cy, dx, dy in ((x, y, 1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
            self.cv.create_line(cx, cy + dy * b, cx, cy, cx + dx * b, cy, fill=LINE_HI, width=px(2), tags="static")
        self.cv.create_line(x + w - cut, y, x + w, y + cut, fill=LINE_HI, width=px(2), tags="static")
        self.cv.create_text(x + px(16), y + px(18), text=title, anchor="w", fill=TEXT2, font=(HUD_SEMI, 9),
                            tags="static")
        self.cv.create_line(x + px(16), y + px(30), x + px(40), y + px(30), fill=LINE_HI, tags="static")
        lx = x + w - px(28)
        for key, label, fn in links:
            item = self.text(lx, y + px(18), label, TEXT2, (HUD_SEMI, 9), "e", "live")
            self.ids[key] = item
            self.cv.tag_bind(item, "<Button-1>", lambda e, f=fn: f())
            self.cv.tag_bind(item, "<Enter>", lambda e, i=item: (self.cv.itemconfig(i, fill=CYAN), self.cv.config(cursor="hand2")))
            self.cv.tag_bind(item, "<Leave>", lambda e, i=item: (self.cv.itemconfig(i, fill=TEXT2), self.cv.config(cursor="")))
            lx -= px(96)

    def text(self, x, y, txt="", color=TEXT, font=(HUD, 10), anchor="w", tag="static"):
        return self.cv.create_text(x, y, text=txt, fill=color, font=font, anchor=anchor, tags=tag)

    def layout(self):
        cv, W, H = self.cv, self.cv.winfo_width(), self.cv.winfo_height()
        cv.delete("static", "live")
        m, top = px(24), px(84)
        self.ids = {}

        # background: faint grid of rings behind the core
        left_w, right_w = px(280), px(400)
        cx0, cx1 = m + left_w + m, W - m - right_w - m
        launch_h, bar_h = px(92), px(52)
        bar_y = H - m - launch_h - px(16) - bar_h
        core_cx, core_cy = (cx0 + cx1) / 2, (top + bar_y) / 2
        rings = list(range(px(120), px(900), px(70)))
        for r in rings:
            cv.create_oval(core_cx - r, core_cy - r, core_cx + r, core_cy + r, outline=GRID, tags="static")
        cv.create_line(cx0, core_cy, cx1, core_cy, fill=GRID, tags="static")
        cv.create_line(core_cx, top, core_cx, bar_y, fill=GRID, tags="static")

        # header
        self.text(m, px(30), "O R I O N", TEXT, (HUD_SEMI, 20))
        self.text(m, px(56), "OPERATIONAL RESPONSE & INTELLIGENCE NETWORK", MUTED, (HUD, 8))
        self.ids["clock"] = self.text(W / 2, px(30), "", TEXT, (HUD_LIGHT, 26), "center", "live")
        self.ids["date"] = self.text(W / 2, px(58), "", TEXT2, (HUD, 9), "center", "live")
        self.ids["temp"] = self.text(W - m, px(30), "", TEXT, (HUD_LIGHT, 22), "e", "live")
        self.ids["sky"] = self.text(W - m, px(58), "", TEXT2, (HUD, 9), "e", "live")
        cv.create_line(m, top - px(12), W - m, top - px(12), fill=LINE, tags="static")
        cv.create_line(m, top - px(12), m + px(80), top - px(12), fill=LINE_HI, width=px(2), tags="static")
        cv.create_line(W - m - px(80), top - px(12), W - m, top - px(12), fill=LINE_HI, width=px(2), tags="static")

        # left: system panel with two gauges and bars
        sys_h = px(330)
        self.panel(m, top, left_w, sys_h, "SYSTEM")
        g = px(96)
        self.gauges = {}
        for i, (key, label) in enumerate((("cpu", "CPU"), ("ram", "MEMORY"))):
            gx, gy = m + px(28) + i * (g + px(32)) + g / 2, top + px(48) + g / 2
            self.gauges[key] = (cv.create_image(gx, gy, tags="live"),
                                self.text(gx, gy - px(2), "", TEXT, (HUD_LIGHT, 16), "center", "live"),
                                self.text(gx, gy + g / 2 + px(14), label, TEXT2, (HUD_SEMI, 8), "center", "live"))
        self.bars = {}
        for i, (key, label) in enumerate((("disk", "DISK C:"), ("power", "POWER"))):
            by = top + px(200) + i * px(40)
            self.text(m + px(16), by, label, TEXT2, (HUD_SEMI, 8))
            val = self.text(m + left_w - px(16), by, "", TEXT, (HUD, 9), "e", "live")
            track = cv.create_rectangle(m + px(16), by + px(12), m + left_w - px(16), by + px(16), fill=LINE,
                                        outline="", tags="static")
            fill = cv.create_rectangle(m + px(16), by + px(12), m + px(16), by + px(16), fill=CYAN, outline="",
                                       tags="live")
            self.bars[key] = (val, fill, cv.coords(track))
        self.text(m + px(16), top + px(280), "PROCESSES", TEXT2, (HUD_SEMI, 8))
        self.ids["procs"] = self.text(m + left_w - px(16), top + px(280), "", TEXT, (HUD, 9), "e", "live")

        # left: network panel with a live chart of download speed
        ny = top + sys_h + px(16)
        nh = H - m - ny
        self.panel(m, ny, left_w, nh, "NETWORK")
        self.text(m + px(16), ny + px(52), "DOWN", TEXT2, (HUD_SEMI, 8))
        self.text(m + px(140), ny + px(52), "UP", TEXT2, (HUD_SEMI, 8))
        self.ids["down"] = self.text(m + px(16), ny + px(74), "", TEXT, (HUD_LIGHT, 16), "w", "live")
        self.ids["up"] = self.text(m + px(140), ny + px(74), "", TEXT, (HUD_LIGHT, 16), "w", "live")
        self.chart_box = (m + px(16), ny + px(100), m + left_w - px(16), ny + nh - px(40))
        x0, y0, x1, y1 = self.chart_box
        for i in range(5):
            yy = y0 + (y1 - y0) * i / 4
            cv.create_line(x0, yy, x1, yy, fill="#08202e", tags="static")
        self.ids["chart"] = cv.create_line(x0, y1, x1, y1, fill=CYAN, width=px(2), tags="live")
        self.ids["uptime"] = self.text(m + px(16), ny + nh - px(20), "", MUTED, (HUD, 8), "w", "live")

        # right: comms panel with the conversation (or the key setup)
        rx = W - m - right_w
        self.panel(rx, top, right_w, H - m - top, "COMMS",
                   (("key", "API KEY", lambda: self.show_setup()), ("voice", "", self.toggle_voice)))
        cv.coords(self.log_item, rx + px(16), top + px(44))
        cv.itemconfig(self.log_item, width=right_w - px(32), height=H - m - top - px(60))
        cv.coords(self.setup_item, rx + px(24), top + px(64))
        cv.itemconfig(self.setup_item, width=right_w - px(48))

        # center: core
        size = int(min(cx1 - cx0, bar_y - top - px(24), px(520)))
        if size != self.core.size:
            self.core.build(size, [r for r in rings if r < size * 0.75])
        self.core.place(core_cx, core_cy)
        cv.tag_raise(self.core.item)
        cv.tag_raise(self.core.label)

        # center: command bar
        cut = px(12)
        by0, by1 = bar_y, bar_y + bar_h
        cv.create_polygon(cx0 + cut, by0, cx1, by0, cx1, by1 - cut, cx1 - cut, by1, cx0, by1, cx0, by0 + cut,
                          fill=PANEL, outline=LINE_HI, tags="static")
        bw = px(96)
        for i, (label, fn, primary) in enumerate((("TALK", self.talk, True), ("SEND", self.send, False))):
            bx1 = cx1 - px(10) - i * (bw + px(8))
            bx0 = bx1 - bw
            rect = cv.create_rectangle(bx0, by0 + px(8), bx1, by1 - px(8), fill=CYAN if primary else FIELD,
                                       outline="" if primary else LINE_HI, tags="static")
            txt = self.text((bx0 + bx1) / 2, (by0 + by1) / 2, label, BG if primary else TEXT, (HUD_SEMI, 10), "center")
            for item in (rect, txt):
                cv.tag_bind(item, "<Button-1>", lambda e, f=fn: f())
                cv.tag_bind(item, "<Enter>", lambda e, r=rect, p=primary: (
                    cv.itemconfig(r, fill=CYAN_SOFT if p else LINE), cv.config(cursor="hand2")))
                cv.tag_bind(item, "<Leave>", lambda e, r=rect, p=primary: (
                    cv.itemconfig(r, fill=CYAN if p else FIELD), cv.config(cursor="")))
        cv.coords(self.entry_item, cx0 + px(20), (by0 + by1) / 2)
        cv.itemconfig(self.entry_item, width=cx1 - cx0 - 2 * bw - px(56))

        # center: quick launch circles
        d = px(56)
        if not self.launch_imgs:
            ring = lambda col: ImageTk.PhotoImage(layer(d, lambda dr, c, k: dr.arc(
                box(c, c * 0.86), 0, 360, fill=rgba(col), width=round(2 * k * S))))
            self.launch_imgs = (ring(LINE_HI), ring(CYAN))
        n = len(APPS)
        for i, (glyph, label, target) in enumerate(APPS):
            ax = cx0 + (cx1 - cx0) * (i + 0.5) / n
            ay = H - m - launch_h + d / 2
            ring = cv.create_image(ax, ay, image=self.launch_imgs[0], tags="static")
            icon = self.text(ax, ay, glyph, TEXT2, (ICONS, 15), "center")
            self.text(ax, ay + d / 2 + px(14), label, TEXT2, (HUD_SEMI, 8), "center")
            for item in (ring, icon):
                cv.tag_bind(item, "<Button-1>", lambda e, t=target: self.launch(t))
                cv.tag_bind(item, "<Enter>", lambda e, r=ring, i=icon: (
                    cv.itemconfig(r, image=self.launch_imgs[1]), cv.itemconfig(i, fill=CYAN), cv.config(cursor="hand2")))
                cv.tag_bind(item, "<Leave>", lambda e, r=ring, i=icon: (
                    cv.itemconfig(r, image=self.launch_imgs[0]), cv.itemconfig(i, fill=TEXT2), cv.config(cursor="")))
        self.refresh_stats()

    # ----- live data -----

    def fetch_weather(self):
        while True:
            try:
                with urllib.request.urlopen("https://wttr.in/?format=%t|%C|%l", timeout=10) as r:
                    temp, sky, place = r.read().decode().strip().split("|")
                self.weather = (temp.replace("+", ""), f"{sky} \u00b7 {place.split(',')[0]}".upper())
            except Exception:  # offline or the service is down: leave the corner empty
                pass
            time.sleep(1800)

    def update_stats(self):
        now = psutil.net_io_counters()
        self.net_rate = ((now.bytes_recv - self.net_last.bytes_recv), (now.bytes_sent - self.net_last.bytes_sent))
        self.net_last = now
        self.net_hist.append(self.net_rate[0])
        self.refresh_stats()
        self.root.after(1000, self.update_stats)

    def refresh_stats(self):
        if not hasattr(self, "ids") or not hasattr(self, "net_rate"):
            return
        cv = self.cv
        now = time.localtime()
        cv.itemconfig(self.ids["clock"], text=time.strftime("%H:%M:%S", now))
        cv.itemconfig(self.ids["date"], text=time.strftime("%A \u00b7 %d %B %Y", now).upper())
        cv.itemconfig(self.ids["temp"], text=self.weather[0])
        cv.itemconfig(self.ids["sky"], text=self.weather[1])
        cv.itemconfig(self.ids["voice"], text="VOICE ON" if self.voice_on.get() else "VOICE OFF")

        cpu, mem = psutil.cpu_percent(), psutil.virtual_memory()
        self.gauge_imgs = {}
        for key, pct in (("cpu", cpu), ("ram", mem.percent)):
            label = f"{pct:.0f}%"
            img, val, _ = self.gauges[key]
            self.gauge_imgs[key] = gauge_image(px(96), pct)
            cv.itemconfig(img, image=self.gauge_imgs[key])
            cv.itemconfig(val, text=label)

        disk = psutil.disk_usage("C:\\" if os.name == "nt" else "/")
        bat = psutil.sensors_battery()
        if bat:
            power = (bat.percent, f"{bat.percent:.0f}%" + (" \u00b7 CHARGING" if bat.power_plugged else ""))
        else:
            power = (0, "PLUGGED IN")  # desktop PC: no battery to show
        cv.itemconfig(self.ids["procs"], text=str(len(psutil.pids())))
        for key, pct, label in (("disk", disk.percent, f"{disk.free / 2**30:.0f} GB FREE"),
                                ("power", *power)):
            val, fill, (x0, y0, x1, y1) = self.bars[key]
            cv.itemconfig(val, text=label)
            cv.coords(fill, x0, y0, x0 + (x1 - x0) * pct / 100, y1)

        def rate(b):
            return f"{b / 2**20:.1f} MB/s" if b >= 2**20 else f"{b / 1024:.0f} KB/s"
        cv.itemconfig(self.ids["down"], text=rate(self.net_rate[0]))
        cv.itemconfig(self.ids["up"], text=rate(self.net_rate[1]))
        x0, y0, x1, y1 = self.chart_box
        peak = max(max(self.net_hist), 1)
        pts = []
        for i, v in enumerate(self.net_hist):
            pts += [x0 + (x1 - x0) * i / 59, y1 - (y1 - y0) * v / peak * 0.9]
        cv.coords(self.ids["chart"], *pts)
        up = int(time.time() - psutil.boot_time())
        cv.itemconfig(self.ids["uptime"], text=f"UPTIME {up // 86400}D {up % 86400 // 3600}H {up % 3600 // 60}M"
                                               f"   \u00b7   PEAK {rate(peak)}")

    def launch(self, target):
        try:
            open_item.call({"target": target})
        except Exception as e:
            self.write("error", f"Couldn't open {target}: {e}")

    # ----- setup -----

    def show_setup(self, error=""):
        self.cv.itemconfig(self.log_item, state="hidden")
        self.cv.itemconfig(self.setup_item, state="normal")
        self.key_entry.delete(0, "end")
        self.key_error.config(text=error, fg=HOT)
        if client:  # already connected: allow going back
            self.cancel_btn.pack(side="left", padx=(px(8), 0))
        else:
            self.cancel_btn.pack_forget()
        self.key_entry.focus()

    def show_chat(self):
        self.cv.itemconfig(self.setup_item, state="hidden")
        self.cv.itemconfig(self.log_item, state="normal")
        self.entry.focus()
        if not self.greeted:
            self.greeted = True
            self.run(lambda: "ORION online. All systems nominal. How may I help you, sir?")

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
            self.key_error.config(text="Paste a key first", fg=HOT)
            return
        self.key_error.config(text="Verifying\u2026", fg=MUTED)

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
                if error:
                    self.key_error.config(text=error, fg=HOT)
                else:
                    set_key(key)
                    self.show_chat()
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    # ----- chat -----

    def placeholder_on(self):
        return self.entry.cget("fg") == MUTED

    def show_placeholder(self):
        if not self.entry.get():
            self.entry.insert(0, self.PLACEHOLDER)
            self.entry.config(fg=MUTED)
            self.entry.icursor(0)

    def clear_placeholder(self, e):
        if self.placeholder_on() and e.char and e.char.isprintable():  # first real keystroke
            self.entry.delete(0, "end")
            self.entry.config(fg=TEXT)

    def toggle_voice(self):
        self.voice_on.set(not self.voice_on.get())
        self.refresh_stats()

    def write(self, kind, text):
        """kind: orion, you, info or error. Safe to call from any thread."""
        def do():
            self.log.config(state="normal")
            if kind in ("orion", "you"):
                self.log.insert("end", "ORION\n" if kind == "orion" else "YOU\n", kind + "_name")
                self.log.insert("end", text + "\n", "text" if kind == "orion" else "you_text")
            else:
                self.log.insert("end", ("\u203a " if kind == "info" else "") + text + "\n", kind)
            self.log.config(state="disabled")
            self.log.see("end")
        self.root.after(0, do)

    def set_status(self, text, active=False):
        self.root.after(0, self.core.set_state, text.lower())

    def send(self, text=None):
        if text is None:
            text = "" if self.placeholder_on() else self.entry.get()
        text = text.strip()
        if not text or self.busy or not client:
            return
        if not self.placeholder_on():
            self.entry.delete(0, "end")
            self.show_placeholder()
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
            except anthropic.AuthenticationError:
                reply = "That API key was rejected, sir. Please enter a valid one."
                self.root.after(0, self.show_setup, "That key was rejected. Check it and try again")
            except anthropic.APIConnectionError:
                reply = "I can't reach my servers, sir. Please check the internet connection."
            except anthropic.APIStatusError as e:
                reply = f"The service returned an error, sir: {e.message}"
            self.write("orion", reply)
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

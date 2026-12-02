"""ORION - Operational Response & Intelligence Network.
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
import socket
import subprocess
import time
import urllib.parse
import urllib.request
import tempfile
import threading
import tkinter as tk
import webbrowser
import xml.etree.ElementTree as ET
from tkinter import messagebox

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import anthropic
import pyautogui
from anthropic import beta_tool
import psutil
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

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
# Everything is laid out on a 1920x1080 design grid and scaled to the window.

BG, BG_GLOW, PANEL, FIELD = "#010812", "#06213d", "#03111f", "#061c33"
LINE, LINE_HI = "#0a3a5c", "#1663a0"
BLUE, BLUE_HI, BLUE_DIM = "#1aa3ff", "#8fdcff", "#0d5d94"
TEXT, TEXT2, MUTED = "#d4efff", "#7fb8dd", "#3f7096"
HOT = "#ff7a45"  # errors
HUD, HUD_SEMI, HUD_COND = "Bahnschrift", "Bahnschrift SemiBold", "Bahnschrift SemiBold Condensed"  # built into Windows
UI, MONO, ICONS = "Segoe UI", "Consolas", "Segoe MDL2 Assets"
NOTES = os.path.join(os.path.dirname(CONFIG), "notes.txt")

# bottom dock: (glyph in Windows' icon font, name, what to open)
DOCK = [("", "Browser", "https://www.google.com"), ("", "YouTube", "https://www.youtube.com"),
        ("", "Music", "spotify"), ("", "Files", "explorer"), ("", "Phone", "Phone Link"),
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
    """App icon: a glowing ring around Orion's three belt stars on a dark tile."""
    k = 4
    n = size * k
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n - 1, n - 1), round(n * 0.22), fill=rgba(PANEL))
    d.arc(box(n / 2, n * 0.36), 0, 360, fill=rgba(BLUE), width=round(n * 0.05))
    r = n * 0.055
    for cx, cy in ((0.36, 0.58), (0.5, 0.5), (0.64, 0.42)):
        d.ellipse((cx * n - r, cy * n - r, cx * n + r, cy * n + r), fill=rgba(BLUE_HI))
    return img.resize((size, size), Image.LANCZOS)


def dark_title_bar(root):
    """Dark Windows title bar in the page color, instead of the default white one."""
    try:
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        for attr, value in ((20, 1), (35, 0x00120801)):  # dark mode; caption color BG as 0x00BBGGRR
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

    def frame(self, x0, y0, x1, y1, cut=16):
        """Panel: dark fill, steel outline with a cut corner, glowing corner brackets."""
        pts = [(x0, y0), (x1 - cut, y0), (x1, y0 + cut), (x1, y1), (x0 + cut, y1), (x0, y1 - cut)]
        self.df.polygon([self.p(*q) for q in pts], fill=rgba(PANEL))
        self.line(pts + [pts[0]], LINE_HI)
        b = 18
        self.line([(x0, y0 + b), (x0, y0), (x0 + b, y0)], BLUE, 2, lit=True)
        self.line([(x1 - b, y1), (x1, y1), (x1, y1 - b)], BLUE, 2, lit=True)
        self.line([(x1 - cut, y0), (x1, y0 + cut)], BLUE, 2, lit=True)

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
    """The animated ring core. Spins faster while ORION listens, thinks or speaks."""
    SPEED = {"idle": 1.0, "listening": 1.0, "thinking": 2.0, "speaking": 0.8}  # per frame; idle runs at 10 fps

    def __init__(self, canvas):
        self.cv, self.state, self.t, self.size = canvas, "idle", 0.0, 0
        self.item = canvas.create_image(0, 0)
        self.label = canvas.create_text(0, 0, text="IDLE", fill=BLUE_HI)

    def build(self, size, bg, U):
        """bg: the HUD background behind the core, so frames can be opaque (much faster for Tk)."""
        self.size, self.bg = size, bg

        def ticks(d, c, k):
            for i in range(120):
                a = math.radians(i * 3)
                inner = 0.88 if i % 10 == 0 else 0.92
                d.line([(c + math.cos(a) * c * 0.97, c + math.sin(a) * c * 0.97),
                        (c + math.cos(a) * c * inner, c + math.sin(a) * c * inner)],
                       fill=rgba(BLUE_DIM, 230 if i % 10 == 0 else 150), width=k * (2 if i % 10 == 0 else 1))

        def segments(d, c, k):
            for a0, a1 in ((0, 52), (64, 140), (152, 170), (196, 292), (306, 346)):
                d.arc(box(c, c * 0.83), a0, a1, fill=rgba(BLUE, 235), width=round(c * 0.035))

        def dashes(d, c, k):
            for i in range(90):
                d.arc(box(c, c * 0.73), i * 4, i * 4 + 1.6, fill=rgba(BLUE_DIM, 220), width=round(c * 0.012))
            for a0, a1 in ((10, 40), (130, 150), (250, 262)):
                d.arc(box(c, c * 0.68), a0, a1, fill=rgba(BLUE_HI), width=round(c * 0.018))

        def reactor(alpha):
            def draw(d, c, k):
                for i in range(12):
                    d.arc(box(c, c * 0.55), i * 30 + 3, i * 30 + 27, fill=rgba(BLUE, alpha), width=round(c * 0.07))
            return draw

        def center(d, c, k):
            d.ellipse(box(c, c * 0.42), fill=(2, 10, 22, 240), outline=rgba(LINE_HI), width=k)
            d.arc(box(c, c * 0.36), 0, 360, fill=rgba(BLUE_DIM, 140), width=k)
            for dx, dy in ((-0.12, 0.05), (0, 0), (0.12, -0.05)):  # Orion's Belt
                x, y = c + dx * c, c + dy * c - c * 0.06
                d.ellipse((x - c * 0.028, y - c * 0.028, x + c * 0.028, y + c * 0.028), fill=rgba("#e9fbff"))

        blur = max(2, round(5 * U))
        self.layers = [(layer(size, ticks), 0.4), (layer(size, segments, blur), -1.2), (layer(size, dashes, blur), 2.2)]
        self.reactor = [layer(size, reactor(a), blur) for a in (110, 170, 255)]
        self.center = layer(size, center)
        self.photo = ImageTk.PhotoImage("RGB", (size, size))
        self.cv.itemconfig(self.item, image=self.photo)
        self.cv.itemconfig(self.label, font=(HUD_SEMI, -max(8, round(15 * U))))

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
        self.root, self.busy, self.greeted = root, False, False
        self.voice_on = tk.BooleanVar(value=True)
        self.weather, self.news, self.tab = ("", "", ""), [], "comms"
        self.net_last = psutil.net_io_counters()
        self.net_rate = (0, 0)
        self.ip = local_ip()
        self.ids, self.day = {}, time.localtime().tm_mday
        root.title("ORION")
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

    def t(self, x, y, txt="", color=TEXT, size=14, family=HUD, anchor="w", key=None, angle=0, width=0):
        item = self.cv.create_text(self.X(x), self.Y(y), text=txt, fill=color, font=self.font(size, family),
                                   anchor=anchor, angle=angle, width=self.u(width) if width else 0, tags="hud")
        if key:
            self.ids[key] = item
        return item

    def clickable(self, item, fn, color=TEXT2, hover=BLUE_HI):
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
        return tk.Entry(self.cv, bg=PANEL, fg=TEXT, insertbackground=BLUE, bd=0, highlightthickness=0,
                        font=(UI, -size), **kw)

    def build_widgets(self):
        cv = self.cv
        self.log = tk.Text(cv, wrap="word", bg=PANEL, fg=TEXT, bd=0, padx=0, pady=0, state="disabled",
                           highlightthickness=0, cursor="arrow", takefocus=0)
        self.notes = tk.Text(cv, wrap="word", bg=PANEL, fg=TEXT, bd=0, padx=0, pady=0, highlightthickness=0,
                             insertbackground=BLUE, undo=True)
        try:
            with open(NOTES, encoding="utf-8") as f:
                self.notes.insert("1.0", f.read())
        except OSError:
            pass
        self.notes.bind("<KeyRelease>", lambda e: self.save_notes_soon())
        self.notes_job = None
        self.log_item = cv.create_window(0, 0, window=self.log, anchor="nw")
        self.notes_item = cv.create_window(0, 0, window=self.notes, anchor="nw", state="hidden")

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

        # API key setup, shown in the comms panel until ORION is connected
        self.setup = tk.Frame(cv, bg=PANEL)
        self.setup_title = tk.Label(self.setup, text="AUTHORIZATION REQUIRED", bg=PANEL, fg=BLUE_HI, anchor="w")
        self.setup_title.pack(fill="x")
        self.setup_text = tk.Label(self.setup, text="Paste your Anthropic API key to bring ORION online. "
                                   "It is saved only on this PC.", bg=PANEL, fg=TEXT2, anchor="w", justify="left")
        self.setup_text.pack(fill="x", pady=(8, 14))
        self.key_entry = tk.Entry(self.setup, show="•", bg=FIELD, fg=TEXT, insertbackground=BLUE, bd=0,
                                  highlightthickness=1, highlightbackground=LINE_HI, highlightcolor=BLUE)
        self.key_entry.pack(fill="x", ipady=7)
        self.key_entry.bind("<Return>", lambda e: self.connect())
        self.key_error = tk.Label(self.setup, text="", bg=PANEL, fg=HOT, anchor="w")
        self.key_error.pack(fill="x", pady=(4, 10))
        row = tk.Frame(self.setup, bg=PANEL)
        row.pack(fill="x")
        self.connect_btn = self.flat_button(row, "CONNECT", self.connect, primary=True)
        self.connect_btn.pack(side="left")
        self.cancel_btn = self.flat_button(row, "CANCEL", self.show_chat)
        self.get_key = tk.Label(self.setup, text="Get a key at console.anthropic.com", bg=PANEL, fg=TEXT2,
                                cursor="hand2")
        self.get_key.pack(anchor="w", pady=(14, 0))
        self.get_key.bind("<Button-1>", lambda e: webbrowser.open("https://console.anthropic.com/settings/keys"))
        self.setup_item = cv.create_window(0, 0, window=self.setup, anchor="nw", state="hidden")

    def flat_button(self, parent, text, command, primary=False):
        bg, fg, hover = (BLUE, BG, BLUE_HI) if primary else (FIELD, TEXT, LINE)
        b = tk.Label(parent, text=text, bg=bg, fg=fg, padx=14, pady=6, cursor="hand2", takefocus=1,
                     highlightthickness=1, highlightbackground=bg, highlightcolor=TEXT)
        for ev in ("<Button-1>", "<Return>", "<space>"):
            b.bind(ev, lambda e: command())
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        return b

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
                p.rect(x - 22, 6, x + 22, 38, outline=BLUE, width=2, lit=True)
                p.line([(x - 22, 42), (x + 22, 42)], BLUE, 3, lit=True)
            self.t(x, 22, f"{d:02d}", TEXT if today else BLUE, 22, HUD_COND, "center")

        # ---- left column ----
        # date ring
        p.ring(120, 150, 82, 8, BLUE)
        p.ticks(120, 150, 64, 70, 60, BLUE_DIM, major=5)
        p.ring(120, 150, 92, 1, LINE_HI, lit=False)
        self.t(120, 112, time.strftime("%B", now).upper(), TEXT2, 18, HUD_SEMI, "center")
        self.t(120, 162, f"{now.tm_mday:02d}", TEXT, 64, HUD_COND, "center")
        p.frame(214, 64, 322, 128, cut=10)
        self.t(228, 84, "", TEXT2, 15, HUD_SEMI, key="weekday")
        self.t(228, 110, "", TEXT, 22, HUD_COND, key="clock")

        # drives
        p.frame(20, 250, 322, 370)
        self.t(36, 266, "STORAGE", BLUE_HI, 12, HUD_SEMI)
        self.drives = []
        parts = [x for x in psutil.disk_partitions(all=False) if "cdrom" not in x.opts][:2]
        for i, part in enumerate(parts):
            y = 302 + i * 44
            name = part.device.rstrip("\\")[:2] if os.name == "nt" else part.mountpoint[:6]
            self.t(36, y, name, BLUE, 26, HUD_COND)
            total = self.t(96, y - 10, "", TEXT2, 12)
            free = self.t(96, y + 10, "", TEXT, 12)
            p.rect(206, y - 3, 306, y + 3, fill=LINE)
            bar = cv.create_rectangle(0, 0, 0, 0, fill=BLUE, outline="", tags="hud")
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
        p.ring(150, 590, 66, 6, BLUE)
        p.ticks(150, 590, 74, 80, 48, BLUE_DIM, major=4)
        p.ring(150, 590, 52, 1, BLUE_DIM, lit=False)
        for i, (label, key) in enumerate((("UP", "up"), ("DOWN", "down"))):
            self.t(150, 562 + i * 30, label, TEXT2, 11, HUD_SEMI, "center")
            self.t(150, 578 + i * 30, "", TEXT, 16, HUD_COND, "center", key=key)
        self.t(36, 590, "NET", BLUE, 14, HUD_SEMI, "center", angle=90)
        self.t(36, 684, "IP", BLUE, 16, HUD_SEMI)
        self.t(64, 684, self.ip, TEXT, 18, HUD_COND)

        # power actions
        for i, (glyph, label, fn) in enumerate((("", "LOCK", self.lock), ("", "RESTART", self.restart),
                                                ("", "SHUT DOWN", self.shutdown))):
            y = 724 + i * 30
            p.ring(44, y, 11, 1.5, BLUE)
            icon = self.t(44, y, glyph, BLUE_HI, 11, ICONS, "center")
            label_item = self.t(66, y, label, TEXT2, 14, HUD_SEMI)
            self.clickable(label_item, fn)
            self.cv.tag_bind(icon, "<Button-1>", lambda e, f=fn: f())

        # search box
        p.frame(20, 818, 322, 884, cut=10)
        p.rect(20, 818, 322, 838, fill="#062844")
        self.t(171, 828, "SEARCH GOOGLE", TEXT, 13, HUD_SEMI, "center")
        p.rect(32, 848, 310, 876, fill=FIELD, outline=LINE_HI)
        self.place(self.search_item, 40, 862, w=262)
        self.search.config(font=(UI, -self.u(14)))

        # ---- centre ----
        p.text(810, 104, "ORION", 92, BLUE, spacing=10, stripes=True)
        p.line([(350, 104), (600, 104)], LINE_HI)
        p.line([(1020, 104), (1290, 104)], LINE_HI)
        self.t(810, 160, "OPERATIONAL RESPONSE & INTELLIGENCE NETWORK", TEXT2, 12, HUD_SEMI, "center")

        core_x, core_y, core_size = 810, 460, 460
        p.ring(core_x, core_y, 262, 3, BLUE, 196, 344)
        p.ticks(core_x, core_y, 268, 280, 74, BLUE_DIM, 196, 344, major=10, lit=True, alpha=210)
        p.ring(core_x, core_y, 296, 1.5, LINE_HI, 150, 220, lit=False)
        p.ring(core_x, core_y, 296, 1.5, LINE_HI, 320, 390, lit=False)
        p.ring(core_x, core_y, 252, 10, BLUE, 30, 70, alpha=200)
        p.ring(core_x, core_y, 252, 10, BLUE, 110, 150, alpha=200)
        self.t(core_x - 172, core_y - 246, "", TEXT, 30, HUD_COND, "center", key="arc_time", angle=35)

        # left wedge: per-core CPU load
        wedge = [(420, 300), (536, 262), (556, 652), (440, 684)]
        p.df.polygon([p.p(*q) for q in wedge], fill=rgba(PANEL, 235))
        p.line(wedge + [wedge[0]], LINE_HI)
        p.line([wedge[0], wedge[1]], BLUE, 2, lit=True)
        p.line([wedge[2], wedge[3]], BLUE, 2, lit=True)
        self.t(432, 480, "SYSTEM DIAGNOSTICS", BLUE_HI, 13, HUD_SEMI, "center", angle=87)
        self.cores = []
        n = min(psutil.cpu_count() or 4, 16)
        bw = 74 / n
        for i in range(n):
            x0 = 458 + i * bw
            p.rect(x0, 330, x0 + bw * 0.6, 620, fill="#06223a")
            self.cores.append((cv.create_rectangle(0, 0, 0, 0, fill=BLUE, outline="", tags="hud"),
                               (x0, 330, x0 + bw * 0.6, 620)))
        self.t(496, 642, "CPU CORES", TEXT2, 10, HUD_SEMI, "center")

        # right: quick links with leader lines from the core
        for i, (name, url) in enumerate(LINKS):
            y = 300 + i * 30
            p.line([(1052, y), (1090, y)], LINE_HI)
            p.ring(1276, y, 6, 1.5, BLUE)
            p.disc(1276, y, 3, BLUE_HI, lit=True)
            self.clickable(self.t(1098, y, name, TEXT2, 15, HUD_SEMI), lambda u=url: webbrowser.open(u))
        p.line([(1090, 290), (1090, 640)], LINE_HI)

        # command bar
        bar = [(420, 742), (1184, 742), (1200, 758), (1200, 798), (436, 798), (420, 782)]
        p.df.polygon([p.p(*q) for q in bar], fill=rgba(PANEL))
        p.line(bar + [bar[0]], BLUE, 1.5, lit=True)
        self.place(self.cmd_item, 440, 770, w=520)
        self.cmd.config(font=(UI, -self.u(17)))
        for i, (label, fn, primary) in enumerate((("TALK", self.talk, True), ("SEND", self.send, False))):
            x1 = 1188 - i * 108
            x0 = x1 - 100
            if primary:
                p.rect(x0, 752, x1, 788, fill=BLUE)
            else:
                p.rect(x0, 752, x1, 788, outline=BLUE, width=1.5, lit=True)
            item = self.t((x0 + x1) / 2, 770, label, BG if primary else TEXT, 15, HUD_SEMI, "center")
            self.cv.tag_bind(item, "<Button-1>", lambda e, f=fn: f())

        # traffic lines
        for i, (label, key) in enumerate((("DOWNLOAD", "dl"), ("UPLOAD", "ul"))):
            y = 832 + i * 40
            p.line([(420, y + 10), (900, y + 10)], LINE_HI)
            p.line([(700, y - 8), (700, y + 10)], BLUE, 1.5, lit=True)
            self.t(420, y, label, TEXT2, 12, HUD_SEMI)
            self.t(690, y, "", TEXT, 12, HUD, "e", key=key + "_rate")
            self.t(900, y, "", TEXT, 12, HUD, "e", key=key + "_total")

        # ---- right column ----
        p.ring(1500, 150, 64, 6, BLUE)
        p.ring(1500, 150, 74, 1.5, BLUE_DIM, 200, 340)
        p.ticks(1500, 150, 50, 54, 36, BLUE_DIM)
        p.line([(1424, 150), (1436, 150)], BLUE, 1.5, lit=True)
        self.t(1500, 152, "", TEXT, 40, HUD_COND, "center", key="temp")
        self.t(1418, 126, "", TEXT, 18, HUD_SEMI, "e", key="city")
        self.t(1418, 150, "", TEXT2, 13, HUD, "e", key="sky")
        self.t(1418, 172, "WEATHER", MUTED, 11, HUD_SEMI, "e")

        p.frame(1620, 84, 1900, 210, cut=12)
        self.t(1760, 102, "SYSTEM", BLUE_HI, 13, HUD_SEMI, "center")
        p.line([(1640, 116), (1880, 116)], LINE_HI)
        for i, (label, key) in enumerate((("CPU", "s_cpu"), ("MEMORY", "s_ram"), ("SWAP", "s_swap"))):
            y = 138 + i * 24
            self.t(1640, y, label, TEXT2, 12, HUD_SEMI)
            self.t(1880, y, "", TEXT, 13, HUD, "e", key=key)

        # comms / notes
        p.frame(1320, 236, 1900, 622)
        p.line([(1340, 272), (1880, 272)], LINE_HI)
        for key, label, x in (("tab_comms", "COMMS", 1340), ("tab_notes", "NOTES", 1420)):
            item = self.t(x, 254, label, BLUE_HI if self.tab == key[4:] else TEXT2, 13, HUD_SEMI, key=key)
            self.cv.tag_bind(item, "<Button-1>", lambda e, k=key[4:]: self.show_tab(k))
            self.cv.tag_bind(item, "<Enter>", lambda e: self.cv.config(cursor="hand2"))
            self.cv.tag_bind(item, "<Leave>", lambda e: self.cv.config(cursor=""))
        self.clickable(self.t(1872, 254, "API KEY", TEXT2, 12, HUD_SEMI, "e", key="key"), lambda: self.show_setup())
        self.clickable(self.t(1780, 254, "", TEXT2, 12, HUD_SEMI, "e", key="voice"), self.toggle_voice)
        for item in (self.log_item, self.notes_item):
            self.place(item, 1340, 284, w=540, h=326)
        self.place(self.setup_item, 1344, 300, w=520)
        self.style_text()

        # news
        p.frame(1320, 640, 1900, 884)
        self.t(1340, 658, "NEWS", BLUE_HI, 13, HUD_SEMI)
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
            p.ring(x, 970, 56, 5, BLUE)
            p.ring(x, 970, 44, 1.5, BLUE_DIM)
            p.ticks(x, 970, 62, 66, 24, BLUE_DIM, 200, 340)
            icon = self.t(x, 970, glyph, BLUE_HI, 34, ICONS, "center")
            label = self.t(x, 1046, name.upper(), MUTED, 11, HUD_SEMI, "center")
            hit = cv.create_oval(self.X(x - 56), self.Y(914), self.X(x + 56), self.Y(1026), outline="", fill="",
                                 tags="hud")
            for item in (hit, icon):
                self.cv.tag_bind(item, "<Button-1>", lambda e, t=target: self.launch(t))
                self.cv.tag_bind(item, "<Enter>", lambda e, a=icon, b=label: (
                    self.cv.itemconfig(a, fill=TEXT), self.cv.itemconfig(b, fill=BLUE_HI), self.cv.config(cursor="hand2")))
                self.cv.tag_bind(item, "<Leave>", lambda e, a=icon, b=label: (
                    self.cv.itemconfig(a, fill=BLUE_HI), self.cv.itemconfig(b, fill=MUTED), self.cv.config(cursor="")))

        # paint the background, then the core on top of its patch of it
        self.bg = p.render((self.X(core_x), self.Y(core_y)))
        self.bg_photo = ImageTk.PhotoImage(self.bg.convert("RGB"))
        cv.itemconfig(self.bg_item, image=self.bg_photo)
        cv.tag_lower(self.bg_item)
        size = self.u(core_size)
        x0, y0 = round(self.X(core_x) - size / 2), round(self.Y(core_y) - size / 2)
        self.core.build(size, self.bg.crop((x0, y0, x0 + size, y0 + size)), self.U)
        self.core.place(x0 + size / 2, y0 + size / 2)
        self.refresh()
        self.refresh_news()

    def style_text(self):
        f = lambda n, fam=UI: (fam, -self.u(n))
        self.log.config(font=f(15))
        self.notes.config(font=f(15))
        self.log.tag_config("orion_name", foreground=BLUE, font=f(13, HUD_SEMI), spacing1=self.u(14))
        self.log.tag_config("you_name", foreground=TEXT2, font=f(13, HUD_SEMI), spacing1=self.u(14))
        self.log.tag_config("text", spacing1=self.u(3), spacing2=self.u(2))
        self.log.tag_config("you_text", foreground=TEXT2, spacing1=self.u(3), spacing2=self.u(2))
        self.log.tag_config("info", foreground=MUTED, font=f(13, MONO), spacing1=self.u(3))
        self.log.tag_config("error", foreground=HOT, font=f(13), spacing1=self.u(3))
        for w, n, fam in ((self.setup_title, 18, HUD_SEMI), (self.setup_text, 14, UI), (self.key_entry, 15, UI),
                          (self.key_error, 13, UI), (self.connect_btn, 14, HUD_SEMI), (self.cancel_btn, 14, HUD_SEMI),
                          (self.get_key, 13, UI)):
            w.config(font=f(n, fam))
        self.setup_text.config(wraplength=self.u(500))

    def dyn_ring(self, key, pct):
        """A ring that fills with pct, drawn over its patch of the background."""
        cx, cy, r, width = self.dyn[key]
        size = self.u(2 * r + 40)
        x0, y0 = round(self.X(cx) - size / 2), round(self.Y(cy) - size / 2)
        rr = r * self.U

        def draw(d, c, k):
            if pct > 0:
                d.arc(box(c, rr * k), -90, -90 + 360 * min(pct, 100) / 100, fill=rgba(BLUE), width=max(1, round(width * self.U * k)))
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

        cpu, mem, swap = psutil.cpu_percent(), psutil.virtual_memory(), psutil.swap_memory()
        set_text("s_cpu", f"{cpu:.0f}%")
        set_text("s_ram", f"{mem.percent:.0f}%")
        set_text("s_swap", f"{swap.percent:.0f}%")
        for (item, (x0, y0, x1, y1)), pct in zip(self.cores, psutil.cpu_percent(percpu=True)):
            cv.coords(item, self.X(x0), self.Y(y1 - (y1 - y0) * pct / 100), self.X(x1), self.Y(y1))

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
        if messagebox.askyesno("ORION", "Restart the computer now?", parent=self.root):
            subprocess.run(["shutdown", "/r", "/t", "0"])

    def shutdown(self):
        if messagebox.askyesno("ORION", "Shut down the computer now?", parent=self.root):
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
        for key in ("comms", "notes"):
            if "tab_" + key in self.ids:  # drawn once the first layout has run
                self.cv.itemconfig(self.ids["tab_" + key], fill=BLUE_HI if key == tab else TEXT2)
        (self.notes if tab == "notes" else self.cmd).focus()

    # ----- setup -----

    def show_setup(self, error=""):
        for item in (self.log_item, self.notes_item):
            self.cv.itemconfig(item, state="hidden")
        self.cv.itemconfig(self.setup_item, state="normal")
        self.key_entry.delete(0, "end")
        self.key_error.config(text=error, fg=HOT)
        if client:  # already connected: allow going back
            self.cancel_btn.pack(side="left", padx=(8, 0))
        else:
            self.cancel_btn.pack_forget()
        self.key_entry.focus()

    def show_chat(self):
        self.cv.itemconfig(self.setup_item, state="hidden")
        self.tab = "notes"  # show_tab switches back to comms and resets the tab colors
        self.show_tab("comms")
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
        self.key_error.config(text="Verifying…", fg=MUTED)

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
        return self.cmd.cget("fg") == MUTED

    def show_placeholder(self):
        if not self.cmd.get():
            self.cmd.insert(0, self.PLACEHOLDER)
            self.cmd.config(fg=MUTED)
            self.cmd.icursor(0)

    def clear_placeholder(self, e):
        if self.placeholder_on() and e.char and e.char.isprintable():  # first real keystroke
            self.cmd.delete(0, "end")
            self.cmd.config(fg=TEXT)

    def toggle_voice(self):
        self.voice_on.set(not self.voice_on.get())
        self.refresh()

    def write(self, kind, text):
        """kind: orion, you, info or error. Safe to call from any thread."""
        def do():
            self.log.config(state="normal")
            if kind in ("orion", "you"):
                self.log.insert("end", "ORION\n" if kind == "orion" else "YOU\n", kind + "_name")
                self.log.insert("end", text + "\n", "text" if kind == "orion" else "you_text")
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
        if not text or self.busy or not client:
            return
        if not self.placeholder_on():
            self.cmd.delete(0, "end")
            self.show_placeholder()
        if self.tab != "comms":
            self.show_tab("comms")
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

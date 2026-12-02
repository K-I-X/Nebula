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
from tkinter import font as tkfont

os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import anthropic
import pyautogui
from anthropic import beta_tool
from PIL import Image, ImageDraw, ImageTk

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
DEEP, CARD, RAISED, RAISED_2, RAISED_3 = "#0b0d12", "#11141b", "#1a1e27", "#232834", "#2b303d"
HAIR, HAIR_FOCUS = "#242833", "#3d4352"
TEXT, TEXT2, MUTED, DIM = "#eceef3", "#a3a9b8", "#7a8296", "#363b47"
BRASS, BRASS_HOVER, ERROR = "#d4a65a", "#e0b76f", "#e5484d"
UI, UI_SEMI, MONO, ICONS = "Segoe UI", "Segoe UI Semibold", "Consolas", "Segoe MDL2 Assets"
MIC = ""  # microphone glyph in Windows' own icon font

S = 1.0  # display scale (1.5 on a 150% screen), set when the window opens


def px(n):
    return round(n * S)


def rounded(w, h, r, fill, outline=None):
    """Anti-aliased rounded rectangle as a Tk image (Tk's own canvas shapes have jagged corners)."""
    k = 4 if w * h < 100_000 else 2  # supersample, less for big panels so resizing stays smooth
    img = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, w * k - 1, h * k - 1), r * k, fill=fill,
                                          outline=outline, width=k if outline else 0)
    return ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))


def stars_image(stars, w, h, lines=()):
    """Draw stars [(x, y, radius, color)] and joining lines, in design units, anti-aliased."""
    k = 4
    img = Image.new("RGBA", (px(w) * k, px(h) * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sc = S * k
    for a, b in lines:
        d.line([(stars[a][0] * sc, stars[a][1] * sc), (stars[b][0] * sc, stars[b][1] * sc)], fill=DIM, width=round(sc))
    for x, y, r, c in stars:
        d.ellipse((x * sc - r * sc, y * sc - r * sc, x * sc + r * sc, y * sc + r * sc), fill=c)
    return ImageTk.PhotoImage(img.resize((px(w), px(h)), Image.LANCZOS))


BELT = [(4, 8), (12, 6), (20, 4)]  # Orion's Belt on a slight tilt: ORION's mark and status light

# Orion as it appears in the sky; Betelgeuse burns orange, Rigel blue-white, the belt in brass
ORION_STARS = [(80, 8, 2.5, TEXT2), (48, 30, 4.5, "#e8975a"), (114, 36, 3, TEXT), (70, 66, 3, BRASS),
               (82, 62, 3, BRASS), (94, 58, 3, BRASS), (56, 106, 3, TEXT), (120, 102, 4.5, "#b9d2ff")]
ORION_LINES = [(0, 1), (0, 2), (1, 3), (2, 5), (3, 4), (4, 5), (3, 6), (5, 7)]


def make_icon(size=256):
    """App icon: the three belt stars on a dark tile."""
    k = 4
    n = size * k
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n - 1, n - 1), round(n * 0.22), fill=CARD)
    r = n * 0.085
    for cx, cy in ((0.27, 0.62), (0.5, 0.5), (0.73, 0.38)):
        d.ellipse((cx * n - r, cy * n - r, cx * n + r, cy * n + r), fill=BRASS)
    return img.resize((size, size), Image.LANCZOS)


def dark_title_bar(root):
    """Dark Windows title bar in the page color, instead of the default white one."""
    try:
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        for attr, value in ((20, 1), (35, 0x00120D0B)):  # dark mode; caption color #0b0d12 as 0x00BBGGRR
            v = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:  # not Windows, or Windows 10 without caption colors
        pass


class Panel(tk.Canvas):
    """Rounded surface that redraws to its size; put content in .inner."""

    def __init__(self, parent, fill, radius, outline=HAIR, pad=0, **kw):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, **kw)
        self.fill, self.r, self.outline, self.pad = fill, radius, outline, pad
        self.inner = tk.Frame(self, bg=fill)
        self.bg_item = self.create_image(0, 0, anchor="nw")
        self.win = self.create_window(pad, pad, window=self.inner, anchor="nw")
        self.bind("<Configure>", self.draw)

    def fit(self):
        """Size the panel to its content."""
        self.inner.update_idletasks()
        self.config(width=self.inner.winfo_reqwidth() + 2 * self.pad,
                    height=self.inner.winfo_reqheight() + 2 * self.pad)

    def set_outline(self, outline):
        self.outline = outline
        self.draw()

    def draw(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        self.img = rounded(w, h, self.r, self.fill, self.outline)
        self.itemconfig(self.bg_item, image=self.img)
        self.itemconfig(self.win, width=w - 2 * self.pad, height=h - 2 * self.pad)


class Button(tk.Canvas):
    """Rounded button. Brass for the one primary action, a raised grey for the rest.
    Reachable with Tab; Enter or Space presses it."""

    def __init__(self, parent, text, command, primary=False, icon=None):
        bg = parent["bg"]
        label_font, icon_font = tkfont.Font(family=UI_SEMI, size=10), tkfont.Font(family=ICONS, size=11)
        icon_w = icon_font.measure(icon) + px(8) if icon else 0
        w, h = label_font.measure(text) + icon_w + px(32), px(36)
        super().__init__(parent, width=w, height=h, bg=bg, highlightthickness=0, bd=0, takefocus=1, cursor="hand2")
        if primary:
            fill, hover, fg, edge, ring = BRASS, BRASS_HOVER, DEEP, None, TEXT
        else:
            fill, hover = (RAISED_2, RAISED_3) if bg == RAISED else (RAISED, RAISED_2)
            fg, edge, ring = TEXT, HAIR, BRASS
        r = px(8)
        self.imgs = {"": rounded(w, h, r, fill, edge), "h": rounded(w, h, r, hover, edge),
                     "f": rounded(w, h, r, fill, ring), "fh": rounded(w, h, r, hover, ring)}
        self.bg_item = self.create_image(0, 0, anchor="nw", image=self.imgs[""])
        x = px(16)
        if icon:
            self.create_text(x, h / 2, text=icon, font=icon_font, fill=fg, anchor="w")
            x += icon_w
        self.create_text(x, h / 2, text=text, font=label_font, fill=fg, anchor="w")
        self.state = {"f": False, "h": False}
        for ev, key, on in (("<Enter>", "h", True), ("<Leave>", "h", False),
                            ("<FocusIn>", "f", True), ("<FocusOut>", "f", False)):
            self.bind(ev, lambda e, k=key, v=on: self.set_state(k, v))
        for ev in ("<Button-1>", "<Return>", "<space>"):
            self.bind(ev, lambda e: command())

    def set_state(self, key, on):
        self.state[key] = on
        self.itemconfig(self.bg_item, image=self.imgs[("f" if self.state["f"] else "") + ("h" if self.state["h"] else "")])


def link(parent, text, command):
    lbl = tk.Label(parent, text=text, font=(UI, 9), bg=parent["bg"], fg=TEXT2, cursor="hand2", takefocus=1)
    lbl.bind("<Button-1>", lambda e: command())
    lbl.bind("<Return>", lambda e: command())
    lbl.bind("<Enter>", lambda e: lbl.config(fg=TEXT))
    lbl.bind("<Leave>", lambda e: lbl.config(fg=TEXT2))
    return lbl


class App:
    PLACEHOLDER = "Message ORION"

    def __init__(self, root: tk.Tk):
        global S
        S = root.winfo_fpixels("1i") / 96
        self.root, self.busy, self.greeted = root, False, False
        root.title("ORION")
        root.geometry(f"{px(560)}x{px(680)}")
        root.minsize(px(420), px(480))
        root.configure(bg=DEEP)
        self.icons = [ImageTk.PhotoImage(make_icon(n)) for n in (64, 32, 16)]
        root.iconphoto(True, *self.icons)
        dark_title_bar(root)

        # header: name on the left; Orion's Belt status, voice toggle and API key on the right
        head = tk.Frame(root, bg=DEEP)
        head.pack(fill="x", padx=px(24), pady=(px(16), px(8)))
        tk.Label(head, text="ORION", font=(UI_SEMI, 13), bg=DEEP, fg=TEXT).pack(side="left")
        link(head, "API key", lambda: self.show_setup()).pack(side="right")
        self.voice_on = tk.BooleanVar(value=True)
        self.voice_link = link(head, "Voice on", self.toggle_voice)
        self.voice_link.pack(side="right", padx=(0, px(16)))
        self.status = tk.Label(head, text="Idle", font=(UI, 9), bg=DEEP, fg=MUTED)
        self.status.pack(side="right", padx=(0, px(16)))
        self.belt_imgs = {on: stars_image([(x, y, 2.5, BRASS if on else DIM) for x, y in BELT], 24, 12)
                          for on in (False, True)}
        self.belt = tk.Label(head, image=self.belt_imgs[False], bg=DEEP)
        self.belt.pack(side="right", padx=(0, px(8)))

        self.body = tk.Frame(root, bg=DEEP)
        self.body.pack(fill="both", expand=True, padx=px(24), pady=(0, px(24)))
        self.chat_view = self.build_chat(self.body)
        self.setup_view = self.build_setup(self.body)
        root.bind("<Control-space>", lambda e: self.talk())
        root.after(100, self.start)

    # ----- views -----

    def build_chat(self, parent):
        view = tk.Frame(parent, bg=DEEP)
        composer = Panel(view, RAISED, px(12), pad=px(8), height=px(52))
        composer.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.log = tk.Text(view, wrap="word", bg=DEEP, fg=TEXT, bd=0, padx=0, pady=0, font=(UI, 11),
                           state="disabled", highlightthickness=0, cursor="arrow", takefocus=0)
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("orion_name", foreground=BRASS, font=(UI_SEMI, 9), spacing1=px(20))
        self.log.tag_config("you_name", foreground=MUTED, font=(UI_SEMI, 9), spacing1=px(20))
        self.log.tag_config("text", spacing1=px(4), spacing2=px(2))
        self.log.tag_config("you_text", foreground=TEXT2, spacing1=px(4), spacing2=px(2))
        self.log.tag_config("info", foreground=MUTED, font=(MONO, 9), spacing1=px(4))
        self.log.tag_config("error", foreground=ERROR, font=(UI, 9), spacing1=px(4))

        bar = composer.inner
        self.entry = tk.Entry(bar, bg=RAISED, fg=TEXT, insertbackground=TEXT, bd=0, font=(UI, 11),
                              highlightthickness=0)
        self.entry.pack(side="left", fill="x", expand=True, padx=(px(8), px(8)))
        self.entry.bind("<Return>", lambda e: self.send())
        self.entry.bind("<Key>", self.clear_placeholder)
        self.entry.bind("<FocusIn>", lambda e: composer.set_outline(HAIR_FOCUS))
        self.entry.bind("<FocusOut>", lambda e: (composer.set_outline(HAIR), self.show_placeholder()))
        Button(bar, "Talk", self.talk, primary=True, icon=MIC).pack(side="right")
        Button(bar, "Send", self.send).pack(side="right", padx=(0, px(8)))
        self.show_placeholder()
        return view

    def build_setup(self, parent):
        view = tk.Frame(parent, bg=DEEP)
        card = Panel(view, CARD, px(16), pad=px(32))
        col = card.inner
        self.orion_img = stars_image(ORION_STARS, 128, 112, ORION_LINES)
        tk.Label(col, image=self.orion_img, bg=CARD).pack(anchor="w", pady=(0, px(24)))
        tk.Label(col, text="Connect ORION to Claude", font=(UI_SEMI, 14), bg=CARD, fg=TEXT,
                 anchor="w").pack(fill="x")
        tk.Label(col, text="Paste your Anthropic API key. It is saved only on this PC.", font=(UI, 10),
                 bg=CARD, fg=TEXT2, anchor="w", justify="left", wraplength=px(360)).pack(fill="x", pady=(px(4), px(20)))
        field = Panel(col, RAISED, px(8), pad=px(10), width=px(360), height=px(40))
        field.pack(anchor="w")
        self.key_entry = tk.Entry(field.inner, show="•", bg=RAISED, fg=TEXT, insertbackground=TEXT, bd=0,
                                  font=(UI, 11), highlightthickness=0)
        self.key_entry.pack(fill="both", expand=True)
        self.key_entry.bind("<Return>", lambda e: self.connect())
        self.key_entry.bind("<FocusIn>", lambda e: field.set_outline(HAIR_FOCUS))
        self.key_entry.bind("<FocusOut>", lambda e: field.set_outline(HAIR))
        self.key_error = tk.Label(col, text="", font=(UI, 9), bg=CARD, fg=ERROR, anchor="w")
        self.key_error.pack(fill="x", pady=(px(4), px(12)))
        row = tk.Frame(col, bg=CARD)
        row.pack(fill="x")
        Button(row, "Connect", self.connect, primary=True).pack(side="left")
        self.cancel_btn = Button(row, "Cancel", self.show_chat)
        link(col, "Get a key at console.anthropic.com",
             lambda: webbrowser.open("https://console.anthropic.com/settings/keys")).pack(anchor="w", pady=(px(20), 0))
        card.fit()
        card.place(relx=0.5, rely=0.45, anchor="center")
        return view

    def show_setup(self, error=""):
        self.chat_view.pack_forget()
        self.setup_view.pack(fill="both", expand=True)
        self.key_entry.delete(0, "end")
        self.key_error.config(text=error, fg=ERROR)
        if client:  # already connected: allow going back
            self.cancel_btn.pack(side="left", padx=(px(8), 0))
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
            self.key_error.config(text="Paste a key first", fg=ERROR)
            return
        self.key_error.config(text="Checking the key…", fg=MUTED)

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
                    self.key_error.config(text=error, fg=ERROR)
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
        self.voice_link.config(text="Voice on" if self.voice_on.get() else "Voice off")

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
            self.belt.config(image=self.belt_imgs[active])
        self.root.after(0, do)

    def send(self, text=None):
        if text is None:
            text = "" if self.placeholder_on() else self.entry.get()
        text = text.strip()
        if not text or self.busy:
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

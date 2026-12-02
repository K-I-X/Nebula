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

# commands never run without approval (no window here, so confirm() says no)
assert "declined" in nebula.run_command.call({"command": "Remove-Item C:\\\\important"})
print("ok")

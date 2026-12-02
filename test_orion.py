"""Self-check without a screen or API: python test_orion.py"""
import sys, types
from unittest import mock

fake = types.ModuleType("pyautogui")
fake.click = mock.Mock()
sys.modules["pyautogui"] = fake
import orion

# every tool produces a valid schema Claude can read
for t in orion.TOOLS:
    d = t.to_dict()
    assert d["name"] and d["input_schema"]["type"] == "object", d

# clicks are scaled from screenshot pixels back to real screen pixels (2560-wide screen -> 2x)
orion.scale = 2560 / orion.SHOT_WIDTH
orion.click.call({"x": 100, "y": 50})
fake.click.assert_called_with(200, 100, clicks=1, button="left")
print("ok")

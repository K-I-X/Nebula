# ORION

**O**perational **R**esponse & **I**ntelligence **N**etwork: a voice and chat assistant for Windows, powered by Claude.

## Install

1. Download **[ORION.exe](https://github.com/K-I-X/Orion/releases/latest/download/ORION.exe)**.
2. Double-click it. Windows may show *"Windows protected your PC"*, because the app isn't code-signed. Click **More info**, then **Run anyway**.
3. The first time it opens, ORION asks for your Claude API key right in its window. Paste it and click **Connect**. ORION checks the key and remembers it. You can change it later with **API KEY** above the conversation.

That's it. You don't need to install Python or type any commands.

## What it does

ORION opens full screen as a HUD. In the middle is ORION's core, a set of rings that spin faster while it listens, thinks and speaks. On the left are live readings of your PC: CPU, memory, disk, battery and network. On the right is the conversation. Across the top are the clock, the date and the local weather.

- **Chat:** type in the command bar and press Enter.
- **Voice:** click **Talk** (or press **Ctrl+Space**) and speak. ORION answers out loud in a British voice. Click **VOICE ON** above the conversation to switch spoken replies off.
- **Screen control:** ORION can see your screen, click, type, press shortcuts, scroll, and open apps, websites and files.
- **Quick launch:** the round buttons open the web, YouTube, music (Spotify), files, Phone Link and Settings.
- **Phone calls:** say "call +44 7700 900123". ORION dials through **Phone Link**, so pair your phone in the Phone Link app first.

Try things like:
- "What's on my screen?"
- "Open YouTube and search for lo-fi music"
- "Open notepad and write a shopping list"
- "Call mum on +44 7700 900123"

**Emergency stop:** push the mouse into any corner of the screen. That stops ORION in the middle of any action.

Your API key is saved only on your PC, in `%APPDATA%\ORION\config.json`.

## How the .exe gets built

Every push to `main` makes GitHub Actions build `ORION.exe` on Windows and attach it to the [latest release](https://github.com/K-I-X/Orion/releases/tag/latest). See `.github/workflows/build.yml`.

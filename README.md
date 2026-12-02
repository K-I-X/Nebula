# NEBULA v0.5

**N**eural **E**xecutive **B**utler for **U**nified **L**ocal **A**utomation: a voice and chat assistant for Windows, powered by Claude, ChatGPT or Gemini. (Earlier builds were called ORION.)

## Install

1. Download **[NEBULA.exe](https://github.com/K-I-X/Orion/releases/latest/download/NEBULA.exe)**.
2. Double-click it. Windows may show *"Windows protected your PC"*, because the app isn't code-signed. Click **More info**, then **Run anyway**.
3. The first time it opens, NEBULA fills the screen with its key setup; nothing else works until a key is connected. It asks which AI to run on, **Claude**, **ChatGPT** or **Gemini**, and for that service's API key, right in its window. Paste the key and click **Connect**. NEBULA checks the key and remembers it. If you used ORION before, NEBULA picks up your Claude key automatically.

That's it. You don't need to install Python or type any commands.

### Claude, ChatGPT or Gemini

Click **AI: …** above the conversation to switch at any time. Each service's key is saved, so switching back is one click.

| AI | Get a key | Notes |
| --- | --- | --- |
| Claude | [console.anthropic.com](https://console.anthropic.com/settings/keys) | Everything works, including **web search** |
| ChatGPT | [platform.openai.com](https://platform.openai.com/api-keys) | No web search |
| Gemini | [aistudio.google.com](https://aistudio.google.com/apikey) | No web search; Google offers a free tier |

Leave **Model** empty and NEBULA picks the newest suitable model your key can use, or type a specific one (for example a cheaper model). Switching AI starts a fresh conversation.

## The HUD

NEBULA opens full screen. Press **F11** for true full screen and **Esc** to leave it.

- **Top:** this month's days with today lit, a **video box** (paste a YouTube link under it and press Enter; click the video to watch it; it also shows whatever NEBULA last played on YouTube), the NEBULA wordmark and the NEBULA SYSTEMS badge.
- **Left:** a date ring with the clock, your drives, an energy ring with uptime and processes, a network ring with your IP, Lock / Restart / Shut down (Restart and Shut down ask first), and a Google search box.
- **Centre:** NEBULA's core, which spins faster while it listens, thinks and speaks, with three fan panels around it: SYSTEM DIAGNOSTICS (a bar for each CPU core), MEMORY STATUS (memory, swap and CPU) and DISK STATUS (how full each drive is). To its right is a list of quick links.
- **Right:** a weather ring, a CPU / memory / swap box, the conversation with a **NOTES** tab (saved automatically), and the top Google News headlines.
- **Bottom:** the command bar, download and upload totals, and a dock of big round app buttons.

### Themes

Click **THEME** above the conversation to cycle through them, or just say *"switch to the gold theme"*:

| Theme | Look |
| --- | --- |
| Nebula (default) | violet |
| Arc | electric blue |
| Crimson | red |
| Emerald | green |
| Gold | amber |

NEBULA remembers your choice.

## What it can do

- **Chat:** type in the command bar and press Enter.
- **Voice:** click **TALK** (or press **Ctrl+Space**) and speak. NEBULA answers out loud in a British voice. Click **VOICE ON** above the conversation to switch spoken replies off. It replies in whatever language you speak.
- **Memory:** tell it things like *"remember my sister is called Mia"*. It keeps them between sessions. Say *"forget Mia"* to remove them.
- **Web search** (Claude only): ask about news, prices, weather, sports scores or anything current.
- **PC controls:** *"volume up"*, *"mute"*, *"next song"*, *"brightness 40"* (laptop screens), *"show the desktop"*, *"lock the PC"*.
- **YouTube:** *"play lo-fi beats"* opens the top result.
- **Reminders:** *"remind me in 20 minutes to take the pizza out"*. NEBULA speaks up and brings its window forward. Reminders are lost if you close NEBULA before they fire.
- **Commands:** NEBULA can run PowerShell for things like finding files or checking system info. **It shows you every command and waits for your OK first.**
- **Screen control:** it can see your screen, click, type, press shortcuts, scroll, and open apps, websites and files.
- **Its own phone number:** see below.

## NEBULA's own phone number

NEBULA can have a real phone number of its own, rented from **Twilio** (about $1–2 a month, plus a few cents per minute or text). With it, NEBULA can:

- **Call someone and speak for you:** *"call Mum and tell her I'll be 10 minutes late"*. NEBULA rings Mum and says it twice in its British voice.
- **Connect you:** *"call Mum"* rings **your mobile** first. Pick up, and NEBULA connects you to Mum, who sees NEBULA's number.
- **Text:** *"text Sam I'm on my way"*. Texts people send to NEBULA's number appear under **TEXTS RECEIVED** and pop up in the conversation.
- **Hang up** and keep **contacts**: *"save Mum as +44 7700 900123"*.

**Setting it up (once):**
1. Make an account at [twilio.com](https://www.twilio.com) and buy a phone number with voice and SMS.
2. In NEBULA, open the **CALL** tab (or click the round **Phone** button in the dock).
3. Paste the **Account SID** and **Auth Token** from the [Twilio console](https://console.twilio.com), NEBULA's new number, and your own mobile number, all with the country code (like +44 or +1). Click **SAVE NUMBER**; NEBULA checks them with Twilio.

The CALL tab also works without voice: type a name or number in **To**, type a **Message**, and click **SPEAK CALL**, **CONNECT ME**, **TEXT** or **HANG UP**. Double-click a contact to put it in **To**.

> **Twilio trial accounts** can only call and text numbers you've verified in the Twilio console, and they play a short trial notice at the start of each call. Upgrading the account removes both limits.
>
> Calls *to* NEBULA's number are handled by whatever you set in the Twilio console (for example, forward them to your mobile). Without a Twilio number, "call …" falls back to opening Phone Link on your PC.

**Emergency stop:** push the mouse into any corner of the screen. That stops NEBULA in the middle of any action.

## Your data

Your API keys, Twilio details, theme, memories (`memory.json`), contacts (`contacts.json`) and notes (`notes.txt`) are saved only on your PC, in `%APPDATA%\NEBULA`. The weather comes from wttr.in, which finds your town from your internet connection, and the headlines come from Google News.

## Credits

Feature ideas such as memory, web search, PC controls, YouTube playback, reminders and the reply style were inspired by **[FatihMakes](https://www.youtube.com/@FatihMakes)'s JARVIS "Mark XXX"**. NEBULA's code is written from scratch and doesn't include theirs (their project is CC BY-NC 4.0).

## How the .exe gets built

Every push to `main` makes GitHub Actions run the tests, build `NEBULA.exe` on Windows and attach it to the [latest release](https://github.com/K-I-X/Orion/releases/tag/latest). See `.github/workflows/build.yml`.

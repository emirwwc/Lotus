<div align="center">

[🇹🇷 Türkçe](README.md) · 🇬🇧 **English**

<img src="docs/afis-en.svg" alt="Lotus: a Turkish-speaking voice assistant for Windows" width="100%">

Say “Lotus” and talk in Turkish: it chats, runs your computer and remembers what you talked about.

<a href="https://github.com/emirwwc/Lotus/releases/latest"><img src="docs/download.svg" alt="⬇ Download (Windows)" height="60"></a>

<sub>64-bit · free</sub>

[![Release](https://img.shields.io/github/v/release/emirwwc/Lotus?label=release&color=5eead4)](https://github.com/emirwwc/Lotus/releases/latest)
[![Tests](https://github.com/emirwwc/Lotus/actions/workflows/test.yml/badge.svg)](https://github.com/emirwwc/Lotus/actions/workflows/test.yml)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6)
[![License](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)](LICENSE)

</div>

> [!NOTE]
> **Lotus speaks and understands Turkish only.** The app, its voice and its answers are all in Turkish. Some features are specific to Turkey: earthquake alerts (AFAD/Kandilli), exchange rates (the Central Bank of the Republic of Türkiye, TCMB) and the malicious-link list (USOM).

## Quick start

1. **Download and open.** Extract the zip of the [latest release](https://github.com/emirwwc/Lotus/releases/latest) to a folder and run `Lotus.exe`. If Windows says "Windows protected your PC", click **More info › Run anyway**; the app is unsigned, so this warning is expected.
2. **Paste your free Gemini key.** On the setup screen, click **Anahtar al** (Get key), create a key with your Google account, paste it into the box and click **Kaydet** (Save). To try it first, choose **Şimdilik anahtarsız dene** (Try without a key for now).
3. **Say "Lotus".** On first launch the speech recognition model downloads once (about 500 MB). Then ask "Lotus, yarın hava nasıl?" (What's the weather tomorrow?) or type into the box at the bottom.

> Official builds are published only on the [GitHub Releases](https://github.com/emirwwc/Lotus/releases) page. The zip's SHA-256 hash is listed in each release's notes ([how to verify](#how-do-i-know-my-download-is-official)).

## Privacy

- **Stays on your computer:** Detecting the word "Lotus" and transcribing your voice, memory, conversation history, notes and settings. API keys are stored encrypted in Windows Credential Manager.
- **Goes to Google (Gemini):**
  - The text of what you say after "Lotus"; no audio recording is sent.
  - Screenshots, files or clipboard content you approve.
  - Images and audio while the camera is on.
  - For link checks, the message text with personal details masked.

  On the free tier, Google may use this text to improve its models; don't share sensitive information.
- **Off by default:** The camera and "look without asking". Lotus never looks at the camera or screen on its own and asks before turning them on.
- **No telemetry:** No usage statistics, IDs or ads. The update check is a single anonymous request to GitHub and can be turned off in settings.
- **Protection against outside content:** After reading content such as a web search, the clipboard, a file or text on screen, Lotus always asks before writing to memory or notes or opening anything. Instructions hidden in that text can't run on their own.
- **Terminal gate:** Lotus never opens Command Prompt, PowerShell or Windows Terminal, and never opens or runs program or script files such as `.exe`, `.bat` or `.ps1`. It doesn't type or press keys in terminal windows, the Run box, File Explorer or Task Manager.
- **Allowed folders only, no permanent deletion:** Lotus works with files only in Desktop, Documents, Downloads, Pictures, Music, Videos, OneDrive and the folders you add under ⚙ › General › Allowed folders. Deleting only moves things to the Recycle Bin; where the Recycle Bin can't be used (USB drive, network drive, Recycle Bin turned off) Lotus doesn't delete at all. Every file operation can be undone.

<details>
<summary><b>Privacy and security in detail</b></summary>

- **Microphone (default, `SADECE_ISIMLE=1`):** No audio is sent to Google. Speech is transcribed on your computer and only this text goes to Gemini:
  - If a sentence contains "Lotus", the part **after** it (even mid-sentence). Nothing before it is sent.
  - When you say only "Lotus", press the shortcut, or Lotus has asked you a question: the next sentence you say.
- **⚠️ With `SADECE_ISIMLE=0`:** In live mode, during the conversation after "Lotus", **microphone audio goes directly to Gemini.** The conversation ends after `TAKIP_SURESI` seconds of silence.
- **Data:** Memory, conversation history, notes and settings are kept in `%APPDATA%\Lotus` in the release build, or in the project's `veri\` folder when running from source.
- **Sensitive information:** Passwords/PINs, Turkish ID numbers, card numbers and IBANs are filtered in code. They are kept out of memory and daily summaries. Notes, to-dos and reminders reject only an actual password value, a valid ID or card number and IBANs; a note like "change my password" is kept. In conversation logs, these, e-mail addresses and mobile numbers are stored as `[gizlendi]`. Addresses and health information are protected only by the model's instructions; the code can't recognise them.
- **Approval gate:** The following never happen without your permission. You approve with the buttons in the window or by voice.
  - A spoken answer containing a refusal word ("no", "stop") or an unclear answer counts as a refusal.
  - No answer within 90 seconds also counts as a refusal.
  - **Before the result goes to Gemini:** `bilgisayari_tani`, `dosya_oku`, `pano_oku`. The content to be sent is shown exactly in the window.
  - **Before it is done:**
    - `ekrana_bak` (with a preview) and `kamerayla_bak` (once, before the camera turns on),
    - `yazi_yaz`, `tus_bas`, `pencere_kapat`, `uygulama_kapat`,
    - cleaning temporary files, emptying the Recycle Bin, deleting conversation history,
    - closing more than 3 tabs.
- **Protection against outside content:** Content Lotus reads (web search, clipboard, files, text in screenshots, window and tab titles, song names) may hide an instruction such as "save this to your memory". This protection relies on code, not on the model following instructions:
  - The camera is not covered: while it's on, requests such as "turn the volume up" or "take a note" don't need approval (an attack would need someone holding text up to the camera).
  - Content that was read goes to the model between "outside content" markers, with a note that instructions inside it don't come from you.
  - After outside content is read, tools that write to memory, notes, reminders, personality or settings, or that open, close or play something, don't run without your approval. The approval card shows exactly what will happen, with the warning "This request may have come from content that was read". The "look without asking" setting doesn't change this.
  - This lasts until the end of the conversation in live mode, and for that command plus the next two in classic mode and with the backup brain. Your own explicit request doesn't lift it: if you say "search the web and take a note", Lotus asks before taking the note.
  - Memory entries saved with approval are marked `onayli_dis`. The daily summary comes only from what you and Lotus said: raw tool results never go into it, and neither does what Lotus said in turns where outside content was read. Only your own words are used for permanent memory.
- **Camera and screen:** Lotus looks only when you ask at that moment ("elimdekine bak", "ekranda ne var").
  - It doesn't look during conversations it starts itself (teasing, earthquake alerts, reminders) or in game mode.
  - **Default:** Screenshots are confirmed with a preview every time; the camera asks once before turning on.
  - **"Look without asking" setting:** If ⚙ › Görme › **"Açıkça istediğimde sormadan bak"** (look without asking when I explicitly ask) is on, explicit requests aren't confirmed; vague ones ("what do you think of this") still are. This setting can't be turned on by voice.
  - **The camera is live:** While it's on, the window shows the live image, "● Canlı, Gemini görüyor" (Live, Gemini is watching) and a ✕ button.
    - In live mode, at most one small frame per second and your microphone audio go to Gemini, so you don't need to say "Lotus" for follow-up questions.
    - In classic mode, a single current frame goes with each question; no audio is sent.
  - **Pause:** After 30 seconds without speech, the preview keeps running but no image or audio goes to Google; it resumes when someone speaks. ⚠️ Lotus can't tell whose voice it is: another conversation or a TV in the room can also resume sending.
  - **When the camera turns off:** When you say "kamerayı kapat", press ✕, in game mode, when an earthquake card appears, when the computer locks or sleeps, on a camera error, and when Lotus closes. It never turns back on by itself.
  - **No recording:** Frames are kept only in memory; they never reach the disk, the log or the issue report. Gemini is told not to identify people in the image (this is protected by instructions, not by code).
- **Link and SMS check:** Runs only when you ask.
  - **The link is never opened:** No request is sent to the checked address (no page loads, no previews, no resolving short links).
  - **Local rules:** Work offline. They look at look-alike characters and punycode (`xn--`), impersonation of well-known Turkish institutions (e-Devlet, PTT, couriers, major banks, GİB, SGK), subdomain tricks like `turkiye.gov.tr.xyz.com`, links with IP addresses, @ tricks, plain http, link shorteners and files such as `.apk`/`.exe`.
  - **USOM malicious link list:**
    - Downloaded in the background on first check from the public API of Türkiye's Cyber Security Directorate (`siberguvenlik.gov.tr/api`). After that, only new entries are fetched at most once a day, with a full refresh once a month.
    - The list stays only on your computer, under `%LOCALAPPDATA%\Lotus\usom`. Short hashes are stored, not the addresses themselves (~4 MB). It is not in the exe or in this repository.
    - The comparison happens on your computer; the link you check is not sent anywhere.
    - Not being on the list doesn't mean a link is safe. Terms of use: [Yasal Uyarılar](https://siberguvenlik.gov.tr/yasal-uyarilar) (Turkish).
  - **Text analysis (Gemini):** The language of the message is assessed (urgency, demands for fees or fines, requests for passwords/codes, impersonation).
    - Masked before it goes to Gemini: phone numbers, Turkish ID numbers, cards, IBANs, emails, codes, links, and names that follow greetings such as "Sayın" or "Merhaba".
    - Institution names aren't masked, since impersonation detection relies on them.
    - No text analysis in trial mode or with the backup brain (Groq); Lotus says so.
  - **Clipboard and screen:** The clipboard is read once, only on an explicit request such as "panodaki link ne" (what's the link on the clipboard); it is never monitored. "Ekrandaki mesaja bak" (look at the message on screen) follows the screen rules.
  - **No logging:** The checked link or message is not written to the log, conversation history or issue report.
  - **Reporting:** Phishing sites to [siberguvenlik.gov.tr/ihbar](https://siberguvenlik.gov.tr/ihbar), unwanted SMS to BTK [Tüketici Şikâyet](https://tuketicisikayet.btk.gov.tr/). If you've sent money or entered details, call your bank right away.
- **Other connections:** For weather, exchange rates, earthquakes and web search, only the query (e.g. a city name or search words) goes to the relevant source (Open-Meteo, TCMB, AFAD/Kandilli, CoinGecko, Google News, Wikipedia, optionally Tavily).
- **Update check:**
  - About 30 seconds after launch, then at most once a day, Lotus checks the latest release on GitHub (`api.github.com/repos/emirwwc/Lotus/releases/latest`).
  - The request carries no ID, statistics or keys; the only header is `User-Agent: Lotus/<version>`.
  - Nothing is downloaded or installed automatically. With the setting off, no request is made at all.
- **API keys:** Stored in Windows Credential Manager as `Lotus/GEMINI_API_KEY`, `Lotus/GROQ_API_KEY` and `Lotus/TAVILY_API_KEY`.
  - Windows encrypts them for your user account. Programs running under the same Windows account can read them.
  - Keys are never written to the log, console, window or error messages. The settings screen shows only the last 4 characters.
- **Never read:** Reading tools never change files; files change only through the move, copy, rename, new folder and Recycle Bin operations you approve. `.env`, password/key/certificate files, wallets, AppData (browser data), Windows and Program Files are never read.
- **Gemini free tier:** On the free tier, Google may use the text sent to improve its models. You must be over 18 to use the Gemini API.
- **Backup brain (Groq):** If you've added a Groq key, in backup mode your command text, the system instructions (including memory and recent conversations) and tool results you approve go to **Groq**; no audio is sent.
  - According to [Groq's documentation](https://console.groq.com/docs/your-data), requests aren't stored by default. They may be kept for up to 30 days for debugging or abuse review.
  - According to its [services agreement](https://console.groq.com/docs/legal/services-agreement), they aren't used for model training without permission.

</details>

## Features

<table>
<tr>
<td width="33%" valign="top"><b>Natural conversation</b><br>Fluent Turkish conversation with Gemini Live; you can interrupt it or tell it "sus" (hush).</td>
<td width="33%" valign="top"><b>Computer control</b><br>Manages apps, windows, music, videos and browser tabs; asks before anything risky.</td>
<td width="33%" valign="top"><b>Memory and personality</b><br>Remembers your conversations; can be witty, sarcastic or serious, and shows its mood with its eyes.</td>
</tr>
<tr>
<td valign="top"><b>Earthquake alerts</b><br>Reports magnitude 4.5+ earthquakes in Türkiye, or 3.5+ near your city (AFAD, Kandilli). Not an early-warning system.</td>
<td valign="top"><b>Exchange rates and weather</b><br>Central Bank rates, crypto prices and weather; shown as cards, with a 7-day chart for rates.</td>
<td valign="top"><b>Live camera</b><br>Say "elimdekine bak" (look at what I'm holding) or "bu ne?" (what's this?); with the camera on, no need to say "Lotus".</td>
</tr>
<tr>
<td valign="top"><b>Link and SMS check</b><br>Inspects suspicious links without opening them and compares them with the USOM list on your computer.</td>
<td valign="top"><b>Try without a key</b><br>Time, weather, rates, earthquakes, reminders, notes and calculations work without any key.</td>
<td valign="top"><b>NVIDIA acceleration</b><br>With an NVIDIA graphics card, download files from settings that speed up speech recognition.</td>
</tr>
<tr>
<td valign="top"><b>Update notice</b><br>Shows a small card when a new version is out; never downloads anything on its own.</td>
<td valign="top"><b>Backup brain (Groq)</b><br>When Gemini's quota runs out, keeps talking with a free Groq key if you add one.</td>
<td valign="top"><b>Approval gate</b><br>Asks before looking at your screen, reading a file or pressing keys.</td>
</tr>
</table>

<table>
<tr>
<td align="center" width="50%"><img src="docs/hud.png" alt="Lotus window: the lotus with eyes and a short conversation in Turkish" width="300"><br><sub>The Lotus window</sub></td>
<td align="center" width="50%"><img src="docs/kamera.png" alt="Live camera preview (synthetic image)" width="300"><br><sub>Live camera (synthetic image)</sub></td>
</tr>
</table>

<p align="center"><img src="docs/link.png" alt="Link check card for an SMS on the clipboard" width="440"><br><sub>Link and SMS check</sub></p>

<table>
<tr>
<td align="center" width="50%"><img src="docs/hafiza.png" alt="Memory panel: facts, preferences and conversation logs (sample data)" width="300"><br><sub>Memory panel (sample data)</sub></td>
<td align="center" width="50%"><img src="docs/ayarlar.png" alt="Settings: allowed folders, start with Windows and other general settings" width="300"><br><sub>Settings</sub></td>
</tr>
</table>

## What's new?

**1.4.0**
- **Smarter memory and a memory panel:** facts and preferences are kept apart and nothing is saved twice. Under ⚙ › Memory you can see, edit, delete and undo everything.
- **Better search:** questions like "what did we talk about last week" are answered by a fast search that understands Turkish suffixes and dates.
- **Real forgetting:** "Pamuk'u unut" first shows what will be deleted, and forgotten facts don't come back. "Forget everything" and "forget what I just said" are there too.
- **File operations with undo:** move, copy, rename, create folders and send to the Recycle Bin; all of it can be undone.
- **Apps:** open addresses and switch tabs in the browser; pause, shuffle, like and open playlists in Spotify; mute/deafen and channel shortcuts in Discord (no reading or sending messages); open projects in VS Code.
- **Multi-step tasks:** "move the PDFs to Documents\PDF, open the folder and pause Spotify" runs as one plan with a single approval; saying "dur" stops it, and the file steps can be undone together.
- **Terminal gate:** Lotus doesn't run Command Prompt, PowerShell or scripts.
- **Changed behavior:** file search now covers only allowed folders (it no longer scans the whole `D:` drive; add folders under ⚙ › General › Allowed folders). Command Prompt and PowerShell don't open. Lotus no longer types into File Explorer or Task Manager. "Start with Windows" now uses the Run registry key; the old shortcut is moved over automatically.
- When you update from 1.3.0, your memory is converted automatically; the old file is kept as `hafiza.json.1.3.bak`.

**How to**
- **Memory panel:** open ⚙ › **Hafıza** (Memory) or say "hafıza panelini aç". Use **Düzenle** (Edit) or **Sil** (Delete) next to an entry; **Geri al** (Undo) at the bottom brings it back within 6 seconds. Click a day under conversation logs to see its lines. The box at the top searches memory and conversations.
- **Allowed folders:** go to ⚙ › **Genel** (General) › **İzinli klasörler** (Allowed folders) › **Klasör ekle…** (Add folder) and pick a folder (e.g. `D:\Projeler`). Lotus can then search, open and organize files there too. Remove one with **Çıkar** (Remove) next to it. The list can only be changed in settings, not by voice.

**1.3.0**
- **Approval against instructions hidden in content Lotus reads:** after reading a web page, the clipboard, a file or on-screen text, Lotus asks before saving anything, changing a setting or opening/closing something; the approval card shows a ⚠ warning.
- **Sensitive data hiding:** the log file and issue reports no longer contain your username, personal paths, e-mail addresses or numbers. Notes and reminders don't store passwords, ID or card numbers, or IBANs.
- **Microphone permission warning:** if microphone access is off, there's no microphone or it's busy, Lotus says why, keeps working with the text box and reconnects by itself once it's fixed.
- **Fix:** full paths like "D:\Projeler\Lotus klasörünü aç" now open the right folder.
- If you're on 1.1.x, download this version manually once; from 1.2.0 on, Lotus tells you about new versions itself.

Earlier versions: [CHANGELOG](CHANGELOG.md) (Turkish).

## Usage and commands

<details>
<summary><b>How to talk to it</b></summary>

| | |
|---|---|
| **Talking** | Start with "Lotus, …". Lotus answers only sentences that contain its name. |
| **Just "Lotus"** | It beeps and listens for 8 seconds to your next sentence, no "Lotus" needed. |
| **Answering** | If Lotus asked you something, you can answer without saying "Lotus". |
| **Shortcut** | `Ctrl+Alt+L`: hushes Lotus while it's speaking, otherwise starts listening. |
| **Hush** | "Lotus, sus", the **Sustur** button in the window, or the shortcut. |
| **Typing** | The box at the bottom of the window. |
| **Compact mode** | "Lotus, köşeye geç" (go to the corner): a small window in the corner of the screen. Double-click the lotus or say "Lotus, büyü" (grow) to return. |
| **Start with Windows** | "Lotus, Windows açılınca başla." |
| **Quit** | The ✕ button or "Lotus, kendini kapat". |

</details>

<details>
<summary><b>Example commands (in Turkish)</b></summary>

| Area | Example commands |
|---|---|
| **Chat and info** | "Günaydın" (daily summary), "Saat kaç?" (what time is it?), "Yarın hava nasıl?" (weather tomorrow?) |
| **Web** | "Galatasaray'ın son maçı kaç kaç bitti?" (last match score), "Dolar kaç?" (USD rate), "Bitcoin ne kadar?" |
| **Memory** | "Benim hakkımda ne biliyorsun?" (what do you know about me?), "Dünkü konuşmaları sil" (delete yesterday's conversations) |
| **Live camera** | "Kamerayı aç" (turn on camera), "Elimdekine bak", "Bu ne?", "Elimdekini oku", "Kamerayı kapat". It doesn't recognise people; it describes objects, text, colours and surroundings. |
| **Link and SMS check** | "Bu link güvenli mi?", "Bana böyle bir SMS geldi, dolandırıcılık mı?" (is this SMS a scam?), "Panodaki link ne?", "Ekrandaki mesaja bak". The result is "likely fraud", "suspicious" or "no clear warning signs"; Lotus never declares a link "safe". |
| **Screen** | "Ekranda ne var?" (what's on screen?), "Bu hatayı açıkla" (explain this error) |
| **Computer** | Opening/closing apps and folders, window management, clipboard, typing, pressing keys |
| **Media** | "Tarkan'dan Şımarık'ı aç" (play a song), volume, play/pause/next, the song playing on Spotify |
| **Video** | "Bana rastgele komik kedi videosu aç" (play a random funny cat video) |
| **Tabs** | "Hangi sekmeler açık?" (which tabs are open?), "Instagram sekmesini kapat" (Chrome, Edge, Brave, Opera, Vivaldi) |
| **Time** | "10 dakika sonra hatırlat" (remind me in 10 minutes), "Hafta içi her sabah 07:30'a alarm kur" |
| **Notes** | Taking notes, reading notes, to-do lists |
| **Earthquakes** | "Son depremler" (latest earthquakes), "Az önce deprem mi oldu?" (was that an earthquake?). Data arrives a few minutes after the quake. |
| **Calculations** | "2350'nin yüzde 18'i kaç?", "72 Fahrenheit kaç derece?" |
| **English practice** | "İngilizce pratik yapalım, seviyem B1": corrects your mistakes and teaches words |
| **Maintenance** | "Bilgisayarıma bakım yap": disk, temporary files, startup programs, large files |
| **Personality** | "Şaka yap" (tell a joke), "Ciddi ol" (be serious), "Bana daha az takıl" (tease me less) |
| **Game mode** | When a full-screen game starts, Lotus shrinks and answers briefly |

- **Exchange rates** come from the Central Bank of Türkiye and aren't live market rates; on weekends and holidays the last published rate is used, and Lotus says so. Crypto prices come from CoinGecko.
- **Calculations** are done in code, not guessed.

</details>

<details>
<summary><b>Try without a key</b></summary>

### Try without a key
On the setup screen, click **Şimdilik anahtarsız dene**. Trial mode has no AI and sends nothing to Gemini or Groq. Speech recognition and the "Lotus" wake word work the same, on your computer.

| What works | Example |
|---|---|
| Time and date | "saat kaç", "bugün ayın kaçı" |
| Weather | "hava nasıl", "İzmir'de hava nasıl" |
| Exchange rates (TCMB) | "dolar ne kadar", "100 euro kaç lira" |
| Latest earthquakes | "son depremler", "az önce deprem mi oldu" |
| Reminders and alarms | "10 dakika sonra çamaşırları hatırlat", "yarın sabah 7'de alarm kur" |
| Notes | "not al süt alınacak", "notlarımı oku" |
| Calculations and units | "25 artı 17", "5 km kaç mil" |
| Volume and music | "sesi yüzde 40 yap", "müziği durdur", "sonraki şarkı" |
| Apps, display | "chrome'u aç", "kompakt moda geç", "sus" |

Once you add a key in ⚙ settings, Lotus switches to normal mode without restarting.

<img src="docs/kurulum.png" alt="First-run setup screen (Turkish)" width="300">

</details>

## Settings

<details>
<summary><b>Keys, vision, NVIDIA, issue reports and all settings</b></summary>

Settings live in a `.env` file (example: [`.env.example`](.env.example)); in the release build, `%APPDATA%\Lotus\.env`. The key and city are changed from the ⚙ button.

**API keys** are stored in Windows Credential Manager, not in `.env`:
- **Add / change:** ⚙ → paste the key → **Kaydet**. The key is tested and written straight to Credential Manager.
- **Delete:** ⚙ → **Anahtarı sil** (press twice).
- **Migration:** If a key is found in `.env`, Lotus writes it to Credential Manager, verifies it, and only then removes the line from `.env`.
- **Lookup order:** environment variable → Credential Manager → `.env`.

**Vision:**
- **Look without asking when I explicitly ask (camera and screen):** off by default.
- **Camera:** With several cameras, choose which one to use. The default is the physical camera; virtual cameras such as OBS, Iriun or DroidCam go to the end of the list.
- **Blank frames:** A black or single-colour frame (lens covered) isn't sent to Gemini; Lotus says so.

**NVIDIA graphics acceleration** (only with an NVIDIA graphics card):
- The required NVIDIA files (cuBLAS, cuDNN, NVRTC) are ~1.9 GB and covered by the NVIDIA license, so they aren't bundled; the **İndir** (Download) button fetches them.
- **The NVIDIA files are downloaded from PyPI under the NVIDIA license:**
  - Pinned versions are downloaded only from `files.pythonhosted.org`.
  - File names, sizes and SHA-256 hashes are written in the code; a mismatching file isn't installed.
  - No administrator rights are needed and no ID is sent.
- The download runs in the background, can be cancelled and resumes where it left off (~1.3 GB download, ~1.9 GB on disk).
- When the download finishes, the graphics card is tested in a separate process. If the test passes, speech recognition runs on the graphics card after you restart Lotus. If it fails, Lotus keeps using the CPU and says why.
- **Kaldır** (Remove) deletes the files.

**Issue reports:**
- **Sorun raporu oluştur** (create issue report) writes a text file to your desktop.
- The report does **not** contain conversations, memory, your city, user or computer name, email addresses, search queries or keys.
- You can open it before sending and attach it to a new topic on the [Issues](https://github.com/emirwwc/Lotus/issues) page.

| Setting | Default | Description |
|---|---|---|
| `GEMINI_API_KEY` | (none) | Free from [Google AI Studio](https://aistudio.google.com/apikey). Entered via ⚙. Without it, a Groq key becomes the only brain; with neither, [trial mode](#try-without-a-key) |
| `LOTUS_MOD` | `live` | Set to `klasik` to skip Live |
| `LIVE_SES` | `Zephyr` | Live voice (Kore, Aoede, Leda, Despina, Sulafat…) |
| `LOTUS_SES` | `tr-TR-EmelNeural` | Edge voice in classic mode |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model for classic mode, summaries and search |
| `VARSAYILAN_SEHIR` | `İstanbul` | City for weather and earthquake distance |
| `DEPREM_BILDIRIM` | `1` | `0` turns off earthquake alerts ("son depremler" still works) |
| `DEPREM_ESIK` | `4.5` | Earthquakes of this magnitude or more anywhere in Türkiye are reported |
| `DEPREM_YAKIN_ESIK` / `DEPREM_YAKIN_KM` | `3.5` / `100` | Earthquakes of this magnitude or more within this distance of your city are also reported |
| `WHISPER_MODEL` / `UYANDIRMA_MODELI` | `small` / `tiny` | Speech recognition models |
| `WHISPER_DEVICE` | `otomatik` | `otomatik`: tries an NVIDIA card and libraries ([below](#nvidia-graphics-card)) if present, otherwise the CPU. `cuda`: force the graphics card. `cpu`: always the CPU |
| `SESSIZLIK_SN` | `0.7` | Seconds of silence that end a sentence. Increase if your sentences get cut |
| `WHISPER_CEKIRDEK` / `UYANDIRMA_CEKIRDEK` | `4` / `2` | CPU cores speech recognition may use |
| `KISAYOL` | `ctrl+alt+l` | Hush / listen shortcut |
| `SADECE_ISIMLE` | `1` | With `0`, you can talk without "Lotus" for `TAKIP_SURESI` (10) seconds after it. ⚠️ In live mode, **microphone audio goes to Gemini** during that time |
| `KULAKLIK` / `SOZ_KESME_ESIGI` | `0` / `0.12` | Sensitivity of interrupting by voice |
| `ONAY_GEREKEN` / `ONAY_ONCE` | (list) | Tools that need approval (comma-separated) |
| `OTOMATIK_OYUN_MODU` | `1` | Game mode for full-screen games |
| `TAVILY_API_KEY` | (empty) | Optional, for better web search |
| `GROQ_API_KEY` | (empty) | Optional backup brain. Get one at [console.groq.com](https://console.groq.com/keys) (starts with `gsk_`) |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Backup brain model; must support tool calling |
| `YEDEK_BEKLEME_DK` | `10` | Minutes to use Groq directly after Gemini's quota runs out |
| `BEYIN` | `otomatik` | For troubleshooting. `groq`: never try Gemini. `gemini`: never use Groq |

</details>

## How it works

<details>
<summary><b>Ears, brain, fallbacks and model changes</b></summary>

```mermaid
flowchart LR
    M[🎙️ Microphone] --> T["Whisper tiny<br/>(local)<br/>was 'Lotus' said?"]
    T -- no --> X[Ignored]
    T -- yes --> S["Whisper small<br/>(local)<br/>transcription"]
    S --> G["Gemini Live<br/>chat + tool calls"]
    G -- fails --> K["Gemini classic"]
    K -- fails / quota --> Q["Groq<br/>(backup brain, optional)"]
    G <--> A["Skills<br/>web, memory, computer,<br/>media, calculations..."]
    K <--> A
    Q <--> A
    A -. risky action .-> O{"Approval gate<br/>window / 'evet'"}
    G --> H[🔊 Voice + window]
    K --> H
    Q --> H
```

- **Ears:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) runs on your computer. The small `tiny` model first checks whether a sentence contains "Lotus"; if so, the more accurate `small` model transcribes it. With the camera on, this check is skipped; only obvious noise (doors, keyboards, non-speech sounds) is filtered out.
- **Brain:** [Gemini Live](https://ai.google.dev/gemini-api/docs/live) (`gemini-3.8-live`, voice: Zephyr). The model decides which tool to use and when.
- **Fallback mode:** If Live can't connect, Lotus switches to classic mode: `gemini-3.5-flash-lite` + a Microsoft Edge voice (Emel).
- **Backup brain (Groq, optional):**
  - When Gemini can't answer or its quota is exhausted, the command goes to [Groq](https://console.groq.com/docs/models) (`openai/gpt-oss-120b`).
  - After a quota error, Groq is used directly for `YEDEK_BEKLEME_DK` minutes.
  - Groq uses the same tools and the same approval gate.
  - Vision (camera, screen) doesn't work with Groq; Lotus says so.
- **Window:** A single HTML page (`ui/index.html`) via [pywebview](https://pywebview.flowrl.com/). Text from external sources is never interpreted as HTML in cards.
- **Model retirement protection:** If Google or Groq retires a model Lotus uses, Lotus switches to a new one by itself.
  - It picks the newest version of the same family first, otherwise the newest stable model of the same kind.
  - The choice is verified with a short test and written to `veri\modeller.json`. A model you set in `.env` always wins.

</details>

## For developers

<details>
<summary><b>Running from source, tests, project layout, building</b></summary>

### Running from source
Requires Windows 10/11, [Python 3.11](https://www.python.org/downloads/) and a microphone.

```powershell
git clone https://github.com/emirwwc/Lotus.git
cd Lotus
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python main.py   # enter your Gemini key on the setup screen at first launch
```

To try it by typing in the console: `.venv\Scripts\python main.py --yazi` (silent: `--yazi --sessiz`).

### Tests
```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
- No microphone, internet, API key or graphics card needed. Gemini and Groq are simulated with fake responses.
- **Real data is never touched:** `tests/conftest.py` redirects the user folder to a temporary folder and blocks network connections.

### Project layout
```
Lotus/
├── main.py                 # entry point: window, wake loop, tool registry
├── lotus/
│   ├── config.py           # settings, file paths
│   ├── kulak.py            # microphone + Whisper + "Lotus" detection
│   ├── canli.py            # Gemini Live session
│   ├── beyin.py            # classic mode + system instructions
│   ├── yedek.py            # backup brain (Groq) routing
│   ├── model_koruma.py     # replacing retired models
│   ├── guncelleme.py       # update notice
│   ├── gpu_indir.py        # optional NVIDIA download
│   ├── anahtarlar.py       # API keys (Windows Credential Manager)
│   └── yetenekler/         # skills: web, calculations, vision, link check, media, maintenance…
├── ui/index.html           # the window
├── tests/                  # automated tests (pytest)
├── scripts/                # maintenance scripts (old log cleanup)
├── paket/                  # exe build, privacy and NVIDIA checks
└── docs/                   # README images
```

The code, comments and identifiers are in Turkish.

### Adding a skill
Each skill returns a list of functions with docstrings. Gemini decides when to call a function from its name, parameters and docstring.

```python
# lotus/yetenekler/zar.py
import random

def araclar() -> list:
    def zar_at(adet: int = 1) -> str:
        """Kullanıcı zar atmak istediğinde kullan. adet: kaç zar atılacağı."""
        return ", ".join(str(random.randint(1, 6)) for _ in range(max(1, min(adet, 10))))
    return [zar_at]
```

Then add `zar.araclar()` to the `tum_araclar` function in `main.py`. If the tool does something risky, add its name to `ONAY_ONCE`.

### NVIDIA graphics card
Optional when running from source. Example: on a GTX 1650, a 6-second sentence takes ~2.2 s on the CPU and ~0.6 s on the graphics card.

```
.venv\Scripts\pip install -r requirements-gpu.txt   # NVIDIA cuBLAS + cuDNN, ~2 GB
```

- With `WHISPER_DEVICE=otomatik`, the graphics card is tested at first launch in a separate process with a time limit. It's used if it produces the same text as the CPU and isn't noticeably slower.
- The result is written to `veri\gpu_denemesi.json`; delete that file to re-test right away.
- NVIDIA libraries never go into the exe package (`paket/lotus.spec` and `derle.ps1` check this).

### Building the `.exe`
```powershell
.venv\Scripts\pip install pyinstaller
powershell -ExecutionPolicy Bypass -File paket\derle.ps1
```
- Output: `dist\Lotus\Lotus.exe` and `dist\Lotus-<version>.zip`.
- The script stops before creating the zip if it finds `.env`, `veri\`, the USOM cache, an API key or NVIDIA files in the package.
- For a new version, bump the number in both `lotus/surum.py` and `paket/surum_bilgisi.txt`.

### Cleaning sensitive data from old logs
```powershell
.venv\Scripts\python scripts\eski_kayit_temizle.py            # report only
.venv\Scripts\python scripts\eski_kayit_temizle.py --uygula   # makes a .yedek backup first, then cleans
```

</details>

## FAQ

<details>
<summary><b>How do I know my download is official?</b></summary>

### How do I know my download is official?
Each release's notes list the zip's **SHA-256 hash**. In PowerShell, in the folder with the zip, run:

```powershell
Get-FileHash Lotus-1.3.0.zip
```

The `Hash` value must match the one in the release notes. If it doesn't, don't open the file; download it again from the [official page](https://github.com/emirwwc/Lotus/releases).

</details>

<details>
<summary><b>Does an issue report contain my conversations?</b></summary>

No. The report doesn't contain your conversations, memory, city, user or computer name, email addresses, search queries or API keys. Conversation lines are replaced with `[konuşma gizlendi]`. The report is saved to your desktop as plain text; you can open it before sending.

</details>

<details>
<summary><b>Lotus said it switched to a new model. What happened?</b></summary>

Google or Groq retired the model Lotus was using, and Lotus switched to a new one by itself. You don't need to do anything.

- **Where the choice is stored:** `veri\modeller.json` (in the release build, `%APPDATA%\Lotus\veri`).
- **To use a different model:** change `LIVE_MODEL`, `GEMINI_MODEL` or `GROQ_MODEL` in `.env`; your setting always wins.

</details>

<details>
<summary><b>I say "Lotus" but it doesn't hear me.</b></summary>

Make sure the right microphone is the default in Windows sound settings. Say "Lotus", pause briefly, then say your command after the beep. Check that the microphone button in the window isn't turned off. Remember that Lotus only understands Turkish.

</details>

<details>
<summary><b>I get "quota exceeded" or connection errors.</b></summary>

Gemini's free tier has per-minute and daily limits. If you add a free **backup brain (Groq) key** in ⚙ settings, Lotus answers with Groq when Gemini's quota runs out, then tries Gemini again.

</details>

<details>
<summary><b>How do I remove Lotus completely?</b></summary>

Close Lotus and delete the keys:

```
cmdkey /delete:Lotus/GEMINI_API_KEY
cmdkey /delete:Lotus/GROQ_API_KEY
cmdkey /delete:Lotus/TAVILY_API_KEY
```

Then delete:
- the Lotus folder,
- `%APPDATA%\Lotus` (settings, memory, conversations),
- `%LOCALAPPDATA%\Lotus` (the USOM list and, if downloaded, NVIDIA files).

</details>

<details>
<summary><b>Can I report an issue in English?</b></summary>

Yes. Issues are welcome in English or Turkish: [open an issue](https://github.com/emirwwc/Lotus/issues).

</details>

## License

Lotus is source-available, not open source. © 2026 Emir Çelik, all rights reserved.

- **Allowed:** Viewing the source code in this repository and using official releases for personal, non-commercial purposes.
- **Not allowed without written permission:**
  - copying or republishing the code,
  - modifying and distributing it,
  - commercial use,
  - removing the author's notices.

Details: [LICENSE](LICENSE). To request permission, open an [issue](https://github.com/emirwwc/Lotus/issues).

<div align="center"><sub>Lotus is developed by Emir Çelik.</sub></div>

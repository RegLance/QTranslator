<p align="center">
  <img src="assets/icon.png" alt="QTranslator" width="96" height="96" />
</p>

<h1 align="center">QTranslator</h1>

<p align="center">
  <a href="./README.md">简体中文</a> | <strong>English</strong>
</p>

<p align="center">
  <strong>A quiet AI translation workbench in your tray — select to translate, screenshot to read, double-click to look up, one click to polish.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License" />
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white" alt="Platform" />
  <img src="https://img.shields.io/badge/python-3.13+-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt&logoColor=white" alt="PyQt6" />
</p>

---

Most translation tools make you do this: **copy → switch windows → paste → wait → switch back**.

QTranslator's workflow is: **select, then keep doing what you were doing.**

- 📄 Hit an unknown word in a paper? **Double-click it** — phonetics, definitions, word forms and a mnemonic float right onto your screen. No dictionary website needed.
- 🖼️ Foreign text in an error dialog, a scanned PDF, or a screenshot? **Drag a screenshot region** — a multimodal LLM "reads" the image and translates it on the spot.
- ✍️ Unsure about the wording of an email? **One-click polish** — changes highlighted in red/green so you see exactly what was improved.
- ⭐ Star the words you look up, and later **the AI weaves them into a short story** — vocabulary review without rote memorization.

It never breaks your flow: you keep working, and it shows up the moment you need it.

<div align="center">
  <img src="Animation.gif" alt="QTranslator demo" width="800" />
</div>

## ✨ What makes it different

| Typical translation tools | QTranslator |
|---|---|
| Images go through traditional OCR first — two disconnected steps | **A multimodal LLM reads the image directly**, then translate / polish / summarize |
| Looking up a word means switching to a dictionary site or app | **Double-click any English word anywhere on screen** — card with phonetics, definitions, mnemonic |
| Phonetics are "improvised" by the LLM — occasional wrong sounds or drifting stress | **Offline lookup in a bundled open phonetic dictionary** (ipa-dict, ~126k US / ~65k UK entries) — dual UK/US IPA, dictionary-grade accuracy |
| A word list that grows into a pile you never open | Starred words are **woven into custom passages** — review by reading, with TTS |
| Polish returns a result; you guess what changed | **Word/phrase-level diff highlighting** — soft red removals, soft green additions |

### 🖼️ LLM Image Translation — screenshot it, don't OCR it

The recognition engine is not traditional OCR but a **multimodal LLM** (OpenAI-compatible vision API): the whole image is handed to the model to "read", and the extracted text flows straight into translate / polish / summarize.

- **Two ways in**: the screenshot button at the corner of the input box (drag a region; Enter / double-click / ✓ to confirm, Esc to cancel), or just `Ctrl+V` an image from the clipboard
- **Independent vision model config**: use your main model for translation and a cheap vision model (e.g. `qwen-vl-plus`) for recognition — or check "Same model for vision" to share one config
- Error screenshots, scanned documents, photos of slides, signs, menus… if the text lives in an image, just frame it

### 📇 Word Cards — your whole screen is a dictionary

Enable "Word lookup (system-wide)" and **double-click any English word anywhere on your desktop** — browser, PDF, Word, code comments — and a card appears instantly:

- **Phonetics (local dictionary lookup), definitions, word forms, mnemonic** — all in one card
- ⭐ Save to your vocabulary with one click; 🔊 hear the pronunciation
- Click outside to close; double-click a new word mid-lookup to switch cards — flipping through words like pages
- Works in-app too (input/output boxes), with separate toggles

### 🔤 Accurate Phonetics — looked up, not guessed by the AI

Many tools let the LLM "improvise" phonetics while translating — occasional wrong sounds, drifting stress, mixed UK/US symbols. QTranslator's English phonetics **never pass through the model**:

- **Exact match against a bundled open dictionary**: [ipa-dict](https://github.com/open-dict-data/ipa-dict) (MIT license), offline, with **125,927** US and **65,119** UK entries. What you see is exactly what the dictionary records — **no model hallucination can alter a sound**.
- **Dual UK / US IPA** shown side by side (merged into one when identical), normalized to the Google / Oxford dictionary display style — familiar, trustworthy, ready to read aloud.
- **Zero network, zero tokens**: matching happens locally in milliseconds, consumes no API quota, and works offline.
- **Two surfaces covered**: word cards and the phonetics of single-word translation results both use this local lookup.
- **Honest fallback**: for rare words absent from the dictionary, translation results keep the model-generated phonetics; word cards prefer silence over error — no phonetic line is shown when the word isn't in the dictionary.
- On by default; set `phonetic.enabled: false` in `config.yaml` to fall back to model-generated phonetics.

### ⭐ Vocabulary + Word Passages — a word list that comes alive

- Tap the **star** in the result pane to save the source + translation pair
- Open the **Vocabulary** hub from the tray: browse, search, double-click to re-translate, delete, export JSON, read aloud
- The killer feature is **Word Passages**: pick a genre (story / news brief / lyrics / poem…), and the AI takes up to **50** starred words (prioritized by review count) and weaves them into a ~**160-word** English passage, streamed and readable aloud — **every word you saved comes back to meet you in a story written just for you**

### ✍️ Polish with Diff — see exactly what the AI changed

Enable "Show polish diff" and the original vs. polished text is compared at **word/phrase level**: soft red = removed/replaced-before, soft green = added/replaced-after. You don't just get a better version — you see *why* it's better. A free writing lesson every time.

## 🧰 More capabilities

- **Selection toolbar** (default) — select text and a floating toolbar appears: Translate / Polish / Summarize / AI Chat in one click, streaming; switchable to the classic icon-button mode, tray "Enable selection" master toggle
- **Selection translate** (default ``Ctrl+` ``) — actively captures the selection; perfect for Excel / PowerPoint where the selection UI is suppressed
- **Custom actions** — drop `.py` extensions into `actions/` to add toolbar buttons; `run(text)` results appear in the AI Chat window, hot-reloaded
- **Selection writing** (`Ctrl+I`) — translation replaces the original in place; optional keep-original, typewriter animation, configurable newline key
- **AI Chat** (`Ctrl+Shift+P`) — multi-session, streaming, Skills, MCP tools, message rewind ↵, one-click context clear, automatic summary compression for long contexts, optional separate API
- **Summarize** — structured summaries of long text
- **Translation history** — persistent; search, copy, read aloud, export JSON, clear
- **TTS** — Edge online / system offline, automatic fallback; Edge voice / rate / volume adjustable
- **Language detection** — Baidu / Google / Bing online (local fallback) or local-only
- **Themes** — dark / light + ocean, forest, purple, warm orange, rose, mint, custom
- **UI language & font** — follow system / Chinese / English, applied instantly; adjustable interface font size
- **Reminders** — interval / one-time / daily / weekly / monthly floating popups
- **Selection blacklist** — hide the selection UI in chosen apps to avoid toolbar conflicts; manual management
- **Launch at login** (startup path self-repairs if the exe moves) and **update check** (title-bar notification)
- **Window behavior** — fixed height / fixed size / remember position / always on top; **fully rebindable hotkeys**

## 🎯 Quick Start

1. Tray → **Settings**: configure **API Key**, **Base URL**, **Model** (OpenAI-compatible)
2. Select text in any app, or open the **translator window** from the tray
3. In Office apps where the selection UI is hidden, use **Selection translate** (default ``Ctrl+` ``, the key below Esc)
4. For image translation: configure the **vision model** in Settings → API (or check "Same model for vision")

## 📖 Usage Guide

### First Run

1. Right-click the tray icon → **Settings**
2. Configure API Key, Base URL, Model (OpenAI-compatible; autofill via the "Provider" dropdown, verify with "Test connection")
3. For image translation, configure the vision model on the same page (or check "Same model for vision")
4. Save — you're ready

### Selection Toolbar vs Selection Hotkey

Select text and a **floating toolbar** appears near the cursor by default: **Translate / Polish / Summarize / AI Chat** in one click (AI Chat prefills the selected text), with streaming output. The toolbar never steals focus and hides when the mouse moves away. Switch to "Translate icon button (classic mode)" in Settings → Selection toolbar; the tray's "Enable selection" item is a master toggle.

To avoid conflicts with built-in selection toolbars, the selection UI is **hidden by default** in apps like **Excel and PowerPoint**. **Select** the content first, then press **Selection translate** (default ``Ctrl+` ``, rebindable in Settings).

If nothing is captured, try **Ctrl+C** first, or make sure focus is inside readable/editable content. Capture paths include editor hooks, UI Automation, `selection-hook`, and clipboard probing.

### Image Translation (Screenshot / Paste)

Recognize text in an image, then translate, polish, or summarize it — two ways:

- **In-app screenshot**: click the screenshot button at the corner of the input box → drag a region → confirm with **Enter / double-click / ✓** (cancel with **Esc / ✗**) → the input box shows `[Image]`
- **Paste an image**: copy an image (screenshot to clipboard, or copy an image file), then **Ctrl+V** into the input box → shows `[Image]`

With the image in the input box, click **Translate / Polish / Summarize** (or press Enter) — the app **calls the multimodal LLM to read the image first**, then runs the action.

**Vision model config**: Settings → API → Vision. Check "Same model for vision" to share the translation config, or uncheck it to set a separate Base URL, API Key and Model (e.g. `qwen-vl-plus`).

### Word Cards

- **In-app**: Settings → Translator Window → enable "Word lookup (in-app)", then double-click a single English word in the input/output box
- **System-wide**: enable "Word lookup (system-wide)", then double-click a word anywhere on the desktop (browser, documents, etc.)
- The card shows phonetics, definitions, word forms and a mnemonic; ⭐ saves it, 🔊 reads it aloud
- Phonetics are **dual UK / US IPA** (matched from the local ipa-dict dictionary, merged when identical); words absent from the dictionary show no phonetic line rather than a model guess
- Click outside to close; double-clicking a new word during a lookup switches the card directly

### AI Chat

- **Entry**: the "AI" button in the translator title bar, Tray → AI Chat, or `Ctrl+Shift+P`
- **Sessions**: create / rename / delete in the left sidebar; conversations stored locally
- **Skills**: pick a Skill from the top selector; add your own via Settings → Selection toolbar → "Open skills folder" (`skills/<name>/SKILL.md`)
- **MCP**: enable configured MCP tools; "Open MCP config" edits server configs with automatic reconnect
- **Context management**: set the model context length ("Test connection" auto-detects it); unlimited history — beyond ~70% of the window, older turns are compressed into a summary
- **Rewind**: hover a message and click ↵ (or right-click → Rewind) to discard later messages and restart from that point
- **Clear context**: one click makes the AI forget the previous conversation
- **API**: Settings → AI Chat → uncheck "Share API config with translation" for separate credentials

### Vocabulary & Word Passages

**Vocabulary**: after translating, tap the **star** in the result pane. Open **Vocabulary** from the tray to browse, search, double-click to re-translate, delete, export JSON, or read aloud.

**Word Passages**: pick a genre at the bottom of the Vocabulary window → **Generate Passage**. Up to 50 starred words (by review count) become a ~160-word English passage; streaming output, stoppable, readable aloud (uses your TTS settings).

### Selection Blacklist

- Blacklisted apps won't show the selection UI (avoids conflicts with Excel/PowerPoint toolbars); use the Selection translate hotkey instead
- Settings → Selection Blacklist: left = active blacklist (click → to remove), right = removed items (click ← to re-add)
- Manual entry: type a process name (e.g. `EXCEL.EXE`; find names in Task Manager → Details)

### Custom Actions

Settings → Selection toolbar → "Open custom actions folder". Drop `.py` files into `actions/` — each file becomes a toolbar button:

```python
ACTION_NAME = "Explain code"   # optional, defaults to the file name
ACTION_ICON = "🧩"             # optional prefix icon

def run(text):
    # text is the current selection; the return value is shown in the AI Chat window
    return "..."
```

Enable an extension in Settings to show its button; files are reloaded on every toolbar popup, so edits apply immediately.

### Reminders

Tray → **Reminders**: interval (every N minutes) / one-time / daily / weekly / monthly, with built-in water / sitting / eye-rest presets or your own text. Each reminder can be toggled, edited or deleted; a silent popup appears at the bottom-right when due.

### UI Language & Font

Settings → Appearance → UI language: follow system / Chinese / English, applied instantly. Settings → Font adjusts the interface font size.

### Translator Window Shortcuts

| Action | Default |
|--------|---------|
| Wake translator window | `Ctrl+O` |
| Selection translate | ``Ctrl+` `` |
| Selection writing | `Ctrl+I` |
| AI Chat | `Ctrl+Shift+P` |
| Close | `Esc` |
| Run default action | `Enter` |
| New line | `Shift+Enter` |

All global hotkeys are rebindable under **Settings → Hotkeys**.

## ⚙️ Configuration

Configuration file **`config.yaml`** lives in the app data directory (**Windows**: `%LOCALAPPDATA%\QTranslator`).

### API format (OpenAI-compatible) & provider cheat sheet

Translate / Polish / Summarize / vocabulary passages / AI Chat / vision all use the **OpenAI-compatible API**: `POST {Base URL}/chat/completions`.

- **Base URL ends at `/v1`** (Zhipu uses `/api/paas/v4`) — do **not** append `/chat/completions`; the app adds it
- Any OpenAI-compatible service or gateway (OneAPI / NewAPI, etc.) works
- Settings → API offers a **"Provider" dropdown** that autofills Base URL and a recommended model, plus a **"Test connection"** button that sends a minimal request with the values currently entered (**no need to save first**); failures come with actionable hints (path / key permissions / model name / rate limit / timeout / proxy)
- The **vision** model must additionally accept image input (`image_url`), e.g. `qwen-vl-plus`, `glm-4v-flash`, `gpt-4o`

| Provider | Base URL | Suggested text model | Suggested vision model |
| --- | --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | `gpt-4o` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | — |
| Qwen (compatible mode) | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | `qwen-vl-plus` |
| Kimi (Moonshot) | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` | `moonshot-v1-8k-vision-preview` |
| Zhipu GLM | `https://open.bigmodel.cn/api/paas/v4` | `glm-4-flash` | `glm-4v-flash` |
| SiliconFlow | `https://api.siliconflow.cn/v1` | `deepseek-ai/DeepSeek-V3` | `Qwen/Qwen2.5-VL-72B-Instruct` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` | `openai/gpt-4o` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` | — |
| Local Ollama | `http://localhost:11434/v1` | `qwen2.5:7b` | `llava` |

> Model names follow the provider console; the table lists common working values. A passing "Test connection" means the combination works.

```yaml
translator:
  api_key: "your-api-key"
  model: "gpt-4o-mini"
  base_url: "https://api.openai.com/v1"
  timeout: 60
  no_proxy: ""

vision:                      # LLM image translation (multimodal)
  use_shared_model: false    # true = share translation URL/Key/model
  api_key: ""
  base_url: ""
  model: "qwen-vl-plus"
  timeout: 60

language_detection:
  engine: "baidu"   # baidu | google | bing | local
  timeout: 3

phonetic:
  enabled: true    # local ipa-dict phonetics replace model-generated ones (dual UK/US)

theme:
  popup_style: "dark"
  custom_accent: "#007AFF"
  custom_bg: "#2d2d2d"
font:
  size: 15

hotkey:
  translator_window: "Ctrl+O"
  writing: "Ctrl+I"
  selection_translate: "Ctrl+`"
  ai_chat: "Ctrl+Shift+P"

tts:
  provider: "edge"
  edge_voice: ""
  edge_rate: "+0%"
  edge_volume: "+0%"

writing:
  keep_original: false

translator_window:
  fixed_height_mode: false
  remember_window_position: false
  default_function: "translate"

startup:
  auto_start: false
```

## 🏗️ Architecture

| Layer | Technology |
|-------|------------|
| UI | PyQt6, borderless layouts, rich theming |
| Translation / Vision | OpenAI-compatible endpoints, SSE streaming; vision via multimodal image API |
| Selection | `selection-hook` (Node native) + UI Automation / clipboard pipeline |
| Global hotkeys | pynput low-level keyboard hook (exact-combo matching, no false triggers) |
| TTS | pyttsx3 / `edge-tts` |
| Language ID | Remote APIs + `langdetect` fallback |
| Phonetics | Offline lookup in bundled **ipa-dict** (MIT); dual UK/US IPA normalized to Google/Oxford style |

## 📁 Project Layout

```
QTranslator/
├── build.py / build.bat        # Freeze / package
├── requirements.txt
├── src/
│   ├── main.py                 # Entry: tray, settings, orchestration
│   ├── config.py
│   ├── core/
│   │   ├── translator.py       # Translate / vision / polish / summarize
│   │   ├── phonetic.py         # Local phonetic dictionary lookup (ipa-dict)
│   │   ├── writing.py
│   │   ├── text_capture.py
│   │   ├── selection_detector.py
│   │   └── reminder.py
│   ├── utils/
│   │   ├── theme.py
│   │   ├── history.py
│   │   ├── vocabulary.py
│   │   ├── hotkey_manager.py
│   │   └── …
│   └── ui/
│       ├── tray_icon.py
│       ├── translate_button.py
│       ├── translator_window.py
│       ├── chat_window.py
│       ├── word_popup.py       # Word cards
│       ├── history_window.py
│       ├── vocabulary_window.py
│       └── …
├── native/
│   └── selection-service.js    # selection-hook service
├── scripts/
└── assets/
    └── phonetic/               # ipa-dict UK / US phonetic dictionaries
```

## 🛠️ Development

**Requirements**: Python **3.13+**, Node.js (for selection-hook).

```bash
pip install -r requirements.txt
cd native && npm install
python src/main.py
```

**Embedded Node.js runtime**

The repo ships `native/node/win-x64/node.exe` (v20.12.0), so a fresh clone can build immediately and **end users do not need Node.js installed**.
When running from source without that file, installing system Node.js (>=18) is enough. To change the version or restore the file:

```bash
python scripts/prepare_node_runtime.py                      # official source + SHA256 verification
python scripts/prepare_node_runtime.py --mirror npmmirror    # faster mirror in China
```

**Portable build**

```bash
python build.py
```

Artifacts under **`dist/`**.

## ⚠️ Disclaimer

- You **must supply** valid API credentials; image translation additionally needs a vision model (or the shared-model option)
- Streaming polish, summaries, word passages, AI chat and vision **consume** your configured LLM quota
- **Online** language detection may transmit short snippets; switch to **local** for more privacy
- **Edge TTS** needs network unless you rely on the **system** voice
- Outputs are machine-generated — verify critical content

## 📄 License

MIT License

---

<p align="center">
  If QTranslator saves you a context switch, consider starring the repo ⭐ and sharing feedback.
</p>
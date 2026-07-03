<div align="center">

<img src="assets/hero.svg" width="100%" alt="Anki Streamliner — Japanese flashcards, forged by AI">

<br>

<img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+">
<img src="https://img.shields.io/badge/MCP-server-6E56CF?style=for-the-badge" alt="MCP server">
<img src="https://img.shields.io/badge/OpenAI-GPT--5--mini-412991?style=for-the-badge&logo=openai&logoColor=white" alt="OpenAI">
<img src="https://img.shields.io/badge/ElevenLabs-TTS-1A1A1A?style=for-the-badge" alt="ElevenLabs">
<img src="https://img.shields.io/badge/Anki-Connect-0088CC?style=for-the-badge&logo=anki&logoColor=white" alt="AnkiConnect">
<img src="https://img.shields.io/badge/License-MIT-A78BFA?style=for-the-badge" alt="MIT License">

<br>

<img src="https://img.shields.io/github/stars/WaromiV/anki-streamliner?style=flat-square&color=a78bfa" alt="Stars">
<img src="https://img.shields.io/github/last-commit/WaromiV/anki-streamliner?style=flat-square&color=67e8f9" alt="Last commit">
<img src="https://img.shields.io/github/languages/top/WaromiV/anki-streamliner?style=flat-square&color=f0abfc" alt="Top language">
<img src="https://img.shields.io/github/repo-size/WaromiV/anki-streamliner?style=flat-square&color=c4b5fd" alt="Repo size">

<br><br>

**Say a word. Get a beautiful, spoken, illustrated Japanese flashcard — synced to every device before you finish the sentence.**

<sub><a href="#-quick-start">Quick start</a> · <a href="#-how-it-works">How it works</a> · <a href="#-the-add_word-tool">The tool</a> · <a href="#-configuration">Config</a> · <a href="#-architecture">Architecture</a></sub>

</div>

---

## ✨ Features

- 🗣️ **One-shot cards** — hand it a word + an example sentence; it builds the whole note.
- 🧠 **LLM-authored fields** — reading, furigana, gloss, and a natural example via `gpt-5-mini`.
- 🔊 **Native-quality audio** — separate ElevenLabs TTS for the headword *and* the sentence (`eleven_multilingual_v2`).
- 🖼️ **Auto illustration** — a memory-hook image per card from `gpt-image`.
- 🃏 **Zero-friction import** — writes media straight to your collection and adds the note through **AnkiConnect**.
- 🌐 **Speaks MCP** — exposed as an `add_word` tool over **SSE / stdio / streamable-HTTP**; drop it into any MCP client.
- 🤖 **Telegram front-end** — bundled bot so you can mine cards from your phone.
- 🔁 **Fire-and-forget** — the tool returns instantly and finishes the card in the background.

---

## 🎏 How it works

<div align="center">
<img src="assets/pipeline.svg" width="100%" alt="Pipeline: word → GPT → TTS + image → AnkiConnect → AnkiWeb">
</div>

> Your word flows left to right: the LLM drafts the fields, ElevenLabs voices it, `gpt-image` illustrates it, AnkiConnect drops the note into your **MINING** deck, and AnkiWeb fans it out to every device.

<table>
<tr>
<td width="58%" valign="top">

## 🃏 Anatomy of a card

Every `add_word` call yields a fully-formed **Kaishi 1.5k**-style note:

- **Furigana** rendered above the headword
- **Headword** + independent **word audio**
- **Gloss** and an LLM-written **example sentence** with the target word emphasised
- A generated **image** for durable recall

All media lands in `collection.media`; the note is de-duplicated before insert.

</td>
<td width="42%" valign="top" align="center">

<img src="assets/card.svg" width="100%" alt="Example generated flashcard">

</td>
</tr>
</table>

---

## 🚀 Quick start

> **Requirements:** Python 3.11+, [Anki](https://apps.ankiweb.net/) running with the [AnkiConnect](https://ankiweb.net/shared/info/2055492159) add-on, and OpenAI + ElevenLabs API keys.

```bash
# 1. clone & install
git clone https://github.com/WaromiV/anki-streamliner.git
cd anki-streamliner
poetry install

# 2. configure
cp .env.example .env      # then fill in your keys

# 3. run the MCP server (SSE on 127.0.0.1:8800 by default)
poetry run anki-mcp --transport sse --host 127.0.0.1 --port 8800
```

Point your MCP client at `http://127.0.0.1:8800/sse` and call **`add_word`**. Prefer stdio? `--transport stdio`.

<details>
<summary>🤖 <b>Run the Telegram bot instead</b></summary>

```bash
poetry run python start_bot.py
```
Set `TELEGRAM_BOT_TOKEN` in `.env`, then message the bot a word + sentence.
</details>

---

## 🧩 The `add_word` tool

| | |
|---|---|
| **Name** | `add_word` |
| **Description** | Create a Japanese flashcard for the supplied word and example sentence. |
| **Input** | `word` — the target word · `sentence` — a representative example |
| **Behaviour** | Kicks off card generation asynchronously and returns immediately, so you can queue the next word right away. |

```jsonc
// example call
{ "word": "蜃気楼", "sentence": "砂漠の遠くに蜃気楼が見えた。" }
```

---

## 🛠 Configuration

All settings are environment variables (see [`.env.example`](.env.example)).

| Variable | Default | What it does |
|---|---|---|
| `OPENAI_API_KEY` | — | LLM fields **and** image generation |
| `ELEVENLABS_API_KEY` | — | Text-to-speech |
| `TELEGRAM_BOT_TOKEN` | — | Optional Telegram front-end |
| `ELEVENLABS_VOICE_ID` | `EXAVITQu4vr4xnSDxMaL` | Voice (a free-tier **premade** voice) |
| `ELEVENLABS_MODEL_ID` | `eleven_multilingual_v2` | TTS model (handles Japanese) |
| `ANKI_CONNECT_URL` | `http://127.0.0.1:8765` | Where AnkiConnect listens |
| `ANKI_PROFILE` | `User 1` | Anki profile (for the media path) |
| `ANKI_DECK_NAME` | `MINING` | Destination deck |
| `ANKI_MODEL_NAME` | `Kaishi 1.5k` | Note type |
| `ANKI_MEDIA_DIR` | *(profile media)* | Override the `collection.media` path |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8800` | Bind address for SSE / HTTP |
| `MCP_TRANSPORT` | `sse` | `sse`, `stdio`, or `streamable-http` |

> [!TIP]
> On the **ElevenLabs free tier**, *library / professional* voices return `402`. Stick to **premade** voice IDs (the default `EXAVITQu4vr4xnSDxMaL` = "Sarah") or upgrade your plan.

---

## 🏗 Architecture

```
MCP client ──/sse──▶ anki-mcp (FastMCP)
                         │
                         ├─ OpenAI      → fields + image
                         ├─ ElevenLabs  → word.mp3 + sentence.mp3
                         └─ AnkiConnect → collection.media + addNote → AnkiWeb
```

The server is a thin **FastMCP** app (`anki_streamliner/mcp_server.py`); all card logic lives in `api/card_service.py`. Run it next to Anki, or headless on a box with a synced collection — either way cards propagate through AnkiWeb.

<details>
<summary>🔐 <b>TLS / HTTPS</b></summary>

<br>

Serve the MCP endpoint over HTTPS with Let's Encrypt certificates:

```bash
sudo certbot certonly --standalone -d your.domain.example

poetry run anki-mcp \
  --transport sse --host 0.0.0.0 --port 9443 \
  --ssl-certfile /etc/letsencrypt/live/your.domain.example/fullchain.pem \
  --ssl-keyfile  /etc/letsencrypt/live/your.domain.example/privkey.pem
```

Equivalent env vars: `MCP_SSL_CERTFILE`, `MCP_SSL_KEYFILE`, `MCP_SSL_CA_CERTS`. The server reads the files at startup — restart after a renewal.
</details>

---

## 🧪 Tests

```bash
poetry run pytest
```

---

<div align="center">

### 📄 License

Released under the **MIT License** — see [`LICENSE`](LICENSE).

<sub>Built with 🍵 for Japanese learners · powered by OpenAI · ElevenLabs · AnkiConnect</sub>

</div>

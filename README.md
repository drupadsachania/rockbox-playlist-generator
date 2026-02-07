# Rockbox Playlist Generator (v1)

A fully local, deterministic playlist generator for Rockbox-based iPods.

This project bridges a modern local Web UI with a stable, reproducible core
engine to generate `.m3u` / `.m3u8` playlists from large local music libraries
(10k+ tracks), without relying on cloud services.

---

## Key Features

- 🎧 **Deterministic Playlist Engine**
  - Same prompt + same seed = same playlist
  - No hidden randomness
  - Fully auditable selection logic

- 🧠 **LLM-Assisted Intent Interpretation**
  - LLM interprets *what you want*
  - Code decides *what gets selected*
  - No LLM control over files or ranking

- 🎼 **Local Audio Feature Extraction**
  - BPM, RMS Energy, Loudness, Brightness
  - Computed locally using `librosa`
  - Cached in SQLite (lazy & batch-based)

- 🖥️ **Local Web UI**
  - Propose → Preview → Approve workflow
  - Inspect LLM intent before committing
  - Preview playlists before exporting
  - Dark UI (OLED-friendly)

- 💾 **Rockbox-Compatible Output**
  - UTF-8 `.m3u` / `.m3u8`
  - Absolute filesystem paths
  - Tested on real Rockbox hardware

- 🔌 **Offline-First**
  - Works fully offline with a local LLM
  - Optional public LLM APIs supported

---

## Architecture Overview

```mermaid
graph TD
    User((User)) <--> Browser[Frontend: HTML/CSS/JS]
    Browser <--> API[Backend: FastAPI]
    API <--> Engine[Core: Indexer/Extractor/Generator]
    Engine <--> DB[(SQLite)]
    Engine <--> Storage[Filesystem: .m3u8]
```

**Important Design Rule**  
> LLMs interpret intent only.  
> They never select tracks or touch file paths.

---

## Requirements

### System
- Python **3.10+**
- Linux or Windows
- Rockbox-based iPod (or any filesystem-based player)

### Python Dependencies
- `fastapi`
- `uvicorn`
- `sqlite3` (stdlib)
- `mutagen`
- `librosa`
- `numpy`
- `pyyaml`
- `requests`

---

## LLM Configuration

The system requires **one LLM backend** for intent interpretation.

### Option A — Local LLM (Recommended)
- Ollama
- llama.cpp
- LM Studio
- Any OpenAI-compatible local endpoint

Example:
```bash
ollama run llama3.1:8b
```

Configure the endpoint in:
`config/llm.yaml`

---

### Option B — Public LLM APIs (Optional)

You may use any public LLM provider that exposes an OpenAI-compatible API.

Supported via environment variables:

```bash
export OPENAI_API_KEY=your_key_here
export OPENAI_BASE_URL=https://api.openai.com/v1
```

**Note:**
No audio files or paths are ever sent to the LLM — only abstract metadata and prompts.

---

## How to Run (Local UI)

```bash
# Start backend
python web/app.py
```

Open in browser:
`web/ui/index.html` (points to `localhost:8000`)

---

## Workflow

1. **Connect Device**
   * Select mounted iPod directory
2. **Scan Library**
   * Fast metadata scan (mutagen)
3. **Analyze Features (Optional)**
   * `python main.py analyze --batch 50`
4. **Propose Playlist**
   * Enter natural-language prompt
5. **Preview**
   * Inspect interpreted intent
   * Review tracklist
6. **Approve**
   * Export playlist to `/Playlists/`

---

## Determinism & Safety

* No playlist is written without explicit approval
* Same prompt + seed = same result
* All failures degrade gracefully
* No silent writes, no hidden behavior

---

## Project Status

**v1 — Stable & Complete**

The core engine and UI are considered locked.
Future work happens in separate branches.

---

## License

MIT

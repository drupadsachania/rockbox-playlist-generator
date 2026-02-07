# Rockbox Playlist Generator

Local-only, offline playlist generator for Rockbox/Fedora using Python and Ollama.

## Setup on Fedora

1.  **Install System Dependencies**:
    ```bash
    sudo dnf install python3 python3-pip
    ```

2.  **Install Python Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

3.  **Ensure Ollama is Running**:
    ```bash
    systemctl start ollama
    # OR
    ollama serve
    ```
    Verify it's running: `curl http://localhost:11434`

4.  **Pull Helper Models**:
    ```bash
    ollama pull llama3
    ```

## Usage

### 1. Index Your Library
Scan your music directory to build the SQLite index.
```bash
python main.py scan /path/to/music/library
```

### 2. Generate a Playlist
Ask for a playlist using natural language.
```bash
python main.py generate "Upbeat 90s rock for working out" --output workout.m3u8
```

## Testing
Run the verification suite (mocks Ollama and local DB).
```bash
python tests.py
```

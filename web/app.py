import os
import sys
import random
import sqlite3
import logging
import json
from typing import Dict, Any, List, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Ensure project root is in path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import core modules
from indexer import Indexer
from features.extractor import FeatureExtractor
from playlist_engine import PlaylistEngine, PlaylistConfig
from llm_adapter import OllamaAdapter

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Rockbox Playlist Generator API")

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_NAME = "library.db"
SCHEMA_FILE = "intent_schema.json"

# Models
class ProposeRequest(BaseModel):
    prompt: str
    seed: int = 42
    model: str = "llama3.1:8b"

class ExportRequest(BaseModel):
    track_paths: List[str] # Or IDs if engine refined, but paths are final for .m3u8
    output_path: str

class ScanRequest(BaseModel):
    directory: str

class AnalyzeRequest(BaseModel):
    batch: int = 50

# Global state / Locks
status = {
    "is_scanning": False,
    "is_analyzing": False,
}

def get_db_stats():
    """Helper to fetch library stats from SQLite."""
    try:
        if not os.path.exists(DB_NAME):
            return {"total_tracks": 0, "analyzed_tracks": 0, "failed_tracks": 0, "percent_complete": 0}
            
        with sqlite3.connect(DB_NAME, timeout=20) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("SELECT COUNT(*) as count FROM tracks")
            total = cursor.fetchone()['count']
            
            # Simple check if audio_features table exists
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='audio_features'")
            if not cursor.fetchone():
                return {"total_tracks": total, "analyzed_tracks": 0, "failed_tracks": 0, "percent_complete": 0}

            cursor.execute("SELECT COUNT(*) as count FROM audio_features WHERE source != 'failed'")
            analyzed = cursor.fetchone()['count']
            
            cursor.execute("SELECT COUNT(*) as count FROM audio_features WHERE source = 'failed'")
            failed = cursor.fetchone()['count']
            
            return {
                "total_tracks": total,
                "analyzed_tracks": analyzed,
                "failed_tracks": failed,
                "percent_complete": (analyzed / total * 100) if total > 0 else 0
            }
    except Exception as e:
        logger.error(f"Error fetching stats: {e}")
        return {"error": str(e)}

@app.get("/api/stats")
async def stats():
    return {
        **get_db_stats(),
        "status": status
    }

@app.post("/api/scan")
async def scan(req: ScanRequest, background_tasks: BackgroundTasks):
    if status["is_scanning"]:
        raise HTTPException(status_code=400, detail="Scan already in progress")
    
    if not os.path.exists(req.directory):
        raise HTTPException(status_code=400, detail=f"Directory not found: {req.directory}")

    def run_scan():
        status["is_scanning"] = True
        try:
            indexer = Indexer(db_path=DB_NAME)
            indexer.scan_directory(req.directory)
        finally:
            status["is_scanning"] = False

    background_tasks.add_task(run_scan)
    return {"message": "Scan started"}

@app.post("/api/analyze")
async def analyze(req: AnalyzeRequest, background_tasks: BackgroundTasks):
    if status["is_analyzing"]:
        raise HTTPException(status_code=400, detail="Analysis already in progress")

    def run_analysis():
        status["is_analyzing"] = True
        try:
            extractor = FeatureExtractor(db_path=DB_NAME)
            extractor.process_unextracted_tracks(batch_size=req.batch)
        finally:
            status["is_analyzing"] = False

    background_tasks.add_task(run_analysis)
    return {"message": "Analysis batch started"}

@app.post("/api/propose")
async def propose(req: ProposeRequest):
    """
    LLM Intent Interpretation + Track Preview.
    Does NOT write to file.
    """
    try:
        if not os.path.exists(SCHEMA_FILE):
             raise HTTPException(status_code=500, detail="Schema missing")
        
        with open(SCHEMA_FILE, 'r') as f:
            schema = json.load(f)

        # 1. Map text to structured Intent (LLM)
        adapter = LLMAdapter.from_config()
        # Use requested model if provided, else follow config
        if hasattr(req, 'model') and req.model:
             adapter.model = req.model
             
        intent = adapter.generate_intent(req.prompt, schema)
        if not intent:
            raise HTTPException(status_code=422, detail="LLM failed to extract intent")

        # 2. Get Candidates (Generator)
        engine = PlaylistEngine(db_path=DB_NAME)
        # We need a method to get full track objects for preview
        # For now, we'll adapt our logic to return full metadata
        
        # NOTE: Using internal methods for preview. In a real refactor, 
        # these would be public or better wrapped.
        candidates = engine._query_candidates(intent)
        scored = engine._score_candidates(candidates, intent)
        # Limit preview to a reasonable number
        selected = engine._select_tracks(scored, PlaylistConfig(), random.Random(req.seed))

        return {
            "intent": intent,
            "tracks": selected[:100] # Return first 100 for preview
        }
    except Exception as e:
        logger.error(f"Proposal failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/export")
async def export(req: ExportRequest):
    """Writes the approved playlist to .m3u8."""
    try:
        with open(req.output_path, 'w', encoding='utf-8') as f:
            f.write("#EXTM3U\n")
            for path in req.track_paths:
                f.write(f"{path}\n")
        return {"status": "success", "file": req.output_path}
    except Exception as e:
        logger.error(f"Export failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/")
async def read_index():
    from fastapi.responses import FileResponse
    return FileResponse(os.path.join(os.path.dirname(__file__), "ui/index.html"))

# Mount static files (for css, js if separated, or just for the UI folder)
app.mount("/ui", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "ui")), name="ui")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

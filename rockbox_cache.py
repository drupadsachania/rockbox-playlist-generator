import sqlite3
import hashlib
import time
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List, Dict, Any

class RockboxCache:
    """
    Manages the local SQLite cache of Rockbox device tracks and enrichment.
    """
    def __init__(self, db_path: str = "rockbox_cache.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            # Device registry
            conn.execute("""
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    db_fingerprint TEXT NOT NULL,
                    mount_point TEXT,
                    last_seen TIMESTAMP NOT NULL,
                    track_count INTEGER,
                    status TEXT DEFAULT 'active'
                )
            """)
            # Track index
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tracks (
                    id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    rockbox_index_id INTEGER,
                    path TEXT NOT NULL,
                    artist TEXT,
                    album TEXT,
                    title TEXT,
                    duration INTEGER,
                    last_synced TIMESTAMP NOT NULL,
                    FOREIGN KEY(device_id) REFERENCES devices(id),
                    UNIQUE(device_id, path)
                )
            """)
            # Semantic enrichment (Spotify, MusicBrainz, etc.)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS enriched_metadata (
                    track_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    provider_track_id TEXT,
                    bpm REAL,
                    energy REAL,
                    valence REAL,
                    danceability REAL,
                    acousticness REAL,
                    era TEXT,
                    match_confidence REAL,
                    fetched_at TIMESTAMP NOT NULL,
                    FOREIGN KEY(track_id) REFERENCES tracks(id)
                )
            """)
            # Performance indexes
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_device ON tracks(device_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_enriched_provider ON enriched_metadata(provider)")
            conn.commit()

    def register_device(self, device_id: str, fingerprint: str, mount_point: str, track_count: int):
        now = int(time.time())
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO devices (id, db_fingerprint, mount_point, last_seen, track_count, status)
                VALUES (?, ?, ?, ?, ?, 'active')
                ON CONFLICT(id) DO UPDATE SET
                    mount_point = excluded.mount_point,
                    last_seen = excluded.last_seen,
                    track_count = excluded.track_count,
                    status = 'active'
            """, (device_id, fingerprint, mount_point, now, track_count))
            conn.commit()

    def upsert_tracks(self, device_id: str, track_batch: List[tuple]):
        """Batch upsert tracks."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("BEGIN TRANSACTION")
            conn.executemany("""
                INSERT INTO tracks (id, device_id, rockbox_index_id, path, artist, album, title, duration, last_synced)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    rockbox_index_id = excluded.rockbox_index_id,
                    last_synced = excluded.last_synced,
                    artist = COALESCE(excluded.artist, artist),
                    album = COALESCE(excluded.album, album),
                    title = COALESCE(excluded.title, title),
                    duration = COALESCE(excluded.duration, duration)
            """, track_batch)
            conn.commit()

    def get_tracks_needing_enrichment(self, limit: int = 10) -> List[Dict]:
        """Fetch tracks that don't have metadata yet."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT t.* FROM tracks t
                LEFT JOIN enriched_metadata e ON t.id = e.track_id
                WHERE e.track_id IS NULL
                LIMIT ?
            """, (limit,)).fetchall()
            return [dict(row) for row in rows]

    def save_enriched_metadata(self, metadata: list):
        """Persist enriched features into the database."""
        now = int(time.time())
        with sqlite3.connect(self.db_path) as conn:
            conn.executemany("""
                INSERT OR REPLACE INTO enriched_metadata (
                    track_id, provider, provider_track_id, bpm, energy, valence, 
                    danceability, acousticness, era, match_confidence, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [(m['track_id'], m['provider'], m['provider_track_id'], m['bpm'], m['energy'], 
                   m['valence'], m['danceability'], m['acousticness'], m['era'], m['confidence'], now) for m in metadata])
            conn.commit()

    def get_stats(self) -> Dict[str, Any]:
        """Get aggregate enrichment statistics."""
        with sqlite3.connect(self.db_path) as conn:
            total_tracks = conn.execute("SELECT count(*) FROM tracks").fetchone()[0]
            enriched_tracks = conn.execute("SELECT count(*) FROM enriched_metadata").fetchone()[0]
            
            return {
                "total": total_tracks,
                "enriched": enriched_tracks,
                "coverage": (enriched_tracks / total_tracks * 100) if total_tracks > 0 else 0
            }

def generate_device_id(idx_path: str) -> tuple[str, str]:
    """Generates a stable device ID and fingerprint from the database index file."""
    path = Path(idx_path)
    stat = path.stat()
    hasher = hashlib.sha256()
    hasher.update(str(stat.st_size).encode())
    hasher.update(str(stat.st_mtime).encode())
    
    with open(idx_path, 'rb') as f:
        hasher.update(f.read(1024))
        
    fingerprint = hasher.hexdigest()
    return fingerprint[:16], fingerprint

def generate_track_id(device_id: str, normalized_path: str) -> str:
    """Generates a stable track ID from device ID and path."""
    hasher = hashlib.sha256()
    hasher.update(device_id.encode())
    hasher.update(normalized_path.encode())
    return hasher.hexdigest()[:32]

import os
import sqlite3
import hashlib
import logging
from typing import Optional, Dict, Any, List, Set

import mutagen

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

DB_NAME = "library.db"
SUPPORTED_EXTENSIONS = {'.mp3', '.flac', '.ogg', '.wav', '.m4a'}

class Indexer:
    """
    Scans a directory structure for audio files and indexes their metadata
    into a SQLite database.
    """

    def __init__(self, db_path: str = DB_NAME):
        """
        Initialize the Indexer with a path to the SQLite database.
        
        Args:
            db_path (str): Path to the SQLite database file.
        """
        self.db_path = db_path
        self.timeout = 20
        self._init_db()

    def _init_db(self):
        """Initialize the SQLite database schema if it doesn't exist."""
        try:
            with sqlite3.connect(self.db_path, timeout=self.timeout) as conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS tracks (
                        id TEXT PRIMARY KEY,
                        path TEXT NOT NULL UNIQUE,
                        artist TEXT,
                        album TEXT,
                        title TEXT,
                        genre TEXT,
                        year INTEGER,
                        bpm INTEGER,
                        duration REAL,
                        last_indexed TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_artist ON tracks(artist)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_genre ON tracks(genre)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_bpm ON tracks(bpm)")
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Database initialization failed: {e}")
            raise

    def _generate_track_id(self, file_path: str) -> str:
        """
        Generate a stable, deterministic ID based on the file path.
        
        Args:
            file_path (str): Absolute path to the file.
            
        Returns:
            str: SHA-256 hash of the normalized path.
        """
        # Normalize path separators for consistency across OS if needed, 
        # though this runs locally on Linux as per constraints.
        normalized_path = os.path.normpath(file_path).encode('utf-8')
        return hashlib.sha256(normalized_path).hexdigest()

    def _parse_metadata(self, file_path: str) -> Dict[str, Any]:
        """
        Extract metadata from an audio file using mutagen.
        
        Args:
            file_path (str): Path to the audio file.
            
        Returns:
            Dict: Extracted metadata fields.
        """
        metadata = {
            'artist': 'Unknown Artist',
            'album': 'Unknown Album',
            'title': os.path.basename(file_path),
            'genre': 'Unknown Genre',
            'year': None,
            'bpm': 0,
            'duration': 0.0
        }

        try:
            audio = mutagen.File(file_path, easy=True)
            if audio is None:
                # Some files might open but return None if format isn't recognized by mutagen.File
                # Attempt to open with specific types if needed, but File usually handles valid extensions.
                logger.warning(f"Could not parse tags for {file_path}")
                return metadata

            # Helper to safely get first item from list tags
            def get_tag(tag_names: List[str], default: Any) -> Any:
                for name in tag_names:
                    if name in audio:
                        val = audio[name]
                        if isinstance(val, list) and val:
                            return val[0]
                        return val
                return default

            metadata['artist'] = get_tag(['artist', 'albumartist'], metadata['artist'])
            metadata['album'] = get_tag(['album'], metadata['album'])
            metadata['title'] = get_tag(['title'], metadata['title'])
            metadata['genre'] = get_tag(['genre'], metadata['genre'])
            
            # Year parsing
            date_str = get_tag(['date', 'year', 'originaldate'], None)
            if date_str:
                try:
                    # Often "2023" or "2023-01-01"
                    metadata['year'] = int(str(date_str)[:4])
                except (ValueError, IndexError):
                    pass

            # BPM
            try:
                bpm_val = get_tag(['bpm'], None)
                if bpm_val:
                    metadata['bpm'] = int(float(bpm_val))
            except ValueError:
                pass

            # Duration
            if hasattr(audio, 'info') and hasattr(audio.info, 'length'):
                metadata['duration'] = audio.info.length

        except Exception as e:
            logger.warning(f"Error parsing {file_path}: {e}")
        
        return metadata

    def scan_directory(self, root_dir: str):
        """
        Recursively scan a directory and index all supported audio files.
        
        Args:
            root_dir (str): The root directory to scan.
        """
        logger.info(f"Starting index of {root_dir}")
        count = 0
        
        # Prepare a list of records to insert/replace
        # For 10,000+ files, batching commits is better for performance.
        batch_size = 500
        batch = []

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                for dirpath, _, filenames in os.walk(root_dir):
                    for filename in filenames:
                        _, ext = os.path.splitext(filename)
                        if ext.lower() in SUPPORTED_EXTENSIONS:
                            full_path = os.path.abspath(os.path.join(dirpath, filename))
                            
                            # Check if file has changed? 
                            # For simplicity in this version, we re-index or use upsert.
                            # 'INSERT OR REPLACE' is used to update metadata if it changed 
                            # (ID is based on path, so path collision = update)
                            
                            meta = self._parse_metadata(full_path)
                            track_id = self._generate_track_id(full_path)
                            
                            record = (
                                track_id,
                                full_path,
                                meta['artist'],
                                meta['album'],
                                meta['title'],
                                meta['genre'],
                                meta['year'],
                                meta['bpm'],
                                meta['duration']
                            )
                            batch.append(record)
                            count += 1

                            if len(batch) >= batch_size:
                                self._commit_batch(cursor, batch)
                                conn.commit() # Flush to disk
                                batch = []
                                print(f"Indexed {count} files...", end='\r')

                # Commit remaining
                if batch:
                    self._commit_batch(cursor, batch)
                    conn.commit()
        except Exception as e:
            logger.error(f"Indexing failed: {e}")
        
        logger.info(f"Indexing complete. Total files: {count}")

    def _commit_batch(self, cursor: sqlite3.Cursor, batch: List[tuple]):
        """Helper to commit a batch of tracks."""
        cursor.executemany("""
            INSERT OR REPLACE INTO tracks 
            (id, path, artist, album, title, genre, year, bpm, duration)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, batch)

if __name__ == "__main__":
    # Simple CLI for testing locally
    import sys
    if len(sys.argv) < 2:
        print("Usage: python indexer.py <directory_to_scan>")
        sys.exit(1)
    
    indexer = Indexer()
    indexer.scan_directory(sys.argv[1])

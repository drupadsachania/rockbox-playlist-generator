import sqlite3
import logging
import random
from typing import Dict, List, Any, Optional

# Configure logging
logger = logging.getLogger(__name__)

DB_NAME = "library.db"

class PlaylistEngine:
    """
    Deterministic engine to select tracks from SQLite based on Intent.
    """

    def __init__(self, db_path: str = DB_NAME):
        self.db_path = db_path

    def generate_playlist(self, intent: Dict[str, Any], output_path: Optional[str] = None) -> List[str]:
        """
        Generates a playlist based on the provided intent.

        Args:
            intent (Dict[str, Any]): Structured intent (from LLM).
            output_path (str, optional): Path to save the .m3u8 file.

        Returns:
            List[str]: List of selected track paths.
        """
        logger.info(f"Generating playlist with intent: {intent}")
        
        candidates = self._query_candidates(intent)
        selected_tracks = self._rank_and_filter(candidates, intent)
        
        track_paths = [t['path'] for t in selected_tracks]
        
        if output_path:
            self._write_m3u(track_paths, output_path)
            
        return track_paths

    def _query_candidates(self, intent: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Constructs and executes a SQL query based on intent filters.
        """
        query = "SELECT id, path, artist, title, genre, bpm, duration, year FROM tracks WHERE 1=1"
        params = []

        # Genre filtering
        # Note: SQLite LIKE is case-insensitive for ASCII, usually sufficient.
        # "genres" in intent is a list. We'll OR them.
        genres = intent.get("genres", [])
        if genres:
            genre_clauses = []
            for g in genres:
                genre_clauses.append("genre LIKE ?")
                params.append(f"%{g}%")
            if genre_clauses:
                query += " AND (" + " OR ".join(genre_clauses) + ")"

        # BPM filtering
        bpm_range = intent.get("bpm_range")
        if bpm_range:
            min_bpm = bpm_range.get("min", 0)
            max_bpm = bpm_range.get("max", 999)
            query += " AND bpm BETWEEN ? AND ?"
            params.extend([min_bpm, max_bpm])

        # Year Bias (Simple Implementation)
        year_bias = intent.get("year_bias")
        if year_bias == "80s":
            query += " AND year BETWEEN 1980 AND 1989"
        elif year_bias == "90s":
            query += " AND year BETWEEN 1990 AND 1999"
        elif year_bias == "00s":
            query += " AND year BETWEEN 2000 AND 2009"
        elif year_bias == "10s":
            query += " AND year BETWEEN 2010 AND 2019"
        elif year_bias == "20s":
            query += " AND year >= 2020"

        # Limit candidates to avoid memory issues with huge libraries
        # But we need enough to filter/rank. 1000 is a safe reasonable limit for a ~50 track playlist.
        query += " LIMIT 1000"

        cursor_results = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(query, params)
                rows = cursor.fetchall()
                for row in rows:
                    cursor_results.append(dict(row))
        except sqlite3.Error as e:
            logger.error(f"Database query failed: {e}")
        
        logger.info(f"Found {len(cursor_results)} candidates.")
        return cursor_results

    def _rank_and_filter(self, candidates: List[Dict[str, Any]], intent: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Applies in-memory ranking, duration limiting, and sorting.
        """
        if not candidates:
            return []

        # 1. Sort/Shuffle
        flow = intent.get("flow", "random")
        year_bias = intent.get("year_bias")

        if year_bias == "latest":
            candidates.sort(key=lambda x: x['year'] or 0, reverse=True)
        elif year_bias == "oldest":
            candidates.sort(key=lambda x: x['year'] or 9999)
        elif flow == "random":
            random.shuffle(candidates)
        # For 'flow' like ramp_up, we'd sort by BPM. 
        elif flow == "ramp_up":
            candidates.sort(key=lambda x: x['bpm'] or 0)
        elif flow == "ramp_down":
            candidates.sort(key=lambda x: x['bpm'] or 0, reverse=True)

        # 2. Select tracks up to duration limit
        target_duration_sec = intent.get("duration_minutes", 60) * 60
        selected = []
        current_duration = 0.0
        seen_artists = set()

        # Artist deduplication (hardcoded rule: avoid back-to-back same artist?)
        # For now, minimal simple dedupe: max 3 tracks per artist per playlist
        artist_counts = {}

        for track in candidates:
            if current_duration >= target_duration_sec:
                break
            
            artist = track['artist'] or "Unknown"
            if artist_counts.get(artist, 0) >= 3:
                continue

            selected.append(track)
            current_duration += (track['duration'] or 0)
            artist_counts[artist] = artist_counts.get(artist, 0) + 1

        logger.info(f"Selected {len(selected)} tracks, Total Duration: {current_duration/60:.2f} min")
        return selected

    def _write_m3u(self, paths: List[str], output_path: str):
        """
        Writes paths to an .m3u8 file (UTF-8).
        """
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write("#EXTM3U\n")
                for p in paths:
                    # Rockbox prefers absolute paths or relative. 
                    # We stored absolute paths in DB.
                    f.write(f"{p}\n")
            logger.info(f"Playlist saved to {output_path}")
        except IOError as e:
            logger.error(f"Failed to write playlist: {e}")

if __name__ == "__main__":
    # Test stub
    # Create dummy intent
    test_intent = {
        "genres": ["Rock"],
        "duration_minutes": 30,
        "flow": "random"
    }
    
    engine = PlaylistEngine()
    # Assuming DB exists and has data
    # engine.generate_playlist(test_intent, "test_playlist.m3u8")

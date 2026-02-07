import sqlite3
import logging
import random
import os
from typing import Dict, List, Any, Optional
from dataclasses import dataclass

# Configure logging
logger = logging.getLogger(__name__)

DB_NAME = "library.db"

@dataclass
class PlaylistConfig:
    """Configuration for playlist generation constraints."""
    max_tracks_per_artist: int = 3
    min_track_distance: int = 5
    target_duration_minutes: int = 60
    allow_explicit: bool = True
    missing_metadata_policy: str = 'warn'  # 'strict', 'relax', 'warn'

class PlaylistEngine:
    """
    Deterministic engine to select tracks from SQLite based on Intent.
    Uses a seeded PRNG for reproducible results.
    """

    def __init__(self, db_path: str = DB_NAME):
        self.db_path = db_path

    def generate_playlist(
        self, 
        intent: Dict[str, Any], 
        seed: int = 0, 
        config: Optional[PlaylistConfig] = None,
        output_path: Optional[str] = None
    ) -> List[str]:
        """
        Generates a playlist based on the provided intent and seed.
        
        Args:
            intent (Dict[str, Any]): Structured intent (from LLM).
            seed (int): Integer seed for deterministic random operations.
            config (PlaylistConfig, optional): Operational constraints.
            output_path (str, optional): Path to save the .m3u8 file.
            
        Returns:
            List[str]: List of selected track IDs (not paths, per requirement).
        """
        if config is None:
            config = PlaylistConfig()

        logger.info(f"Generating playlist (Seed: {seed}, Intent: {intent})")
        
        # Initialize the single source of randomness
        rng = random.Random(seed)
        
        # 1. Fetch Candidates (Broad Filtering)
        candidates = self._query_candidates(intent)
        
        if not candidates:
            logger.warning("No candidates found matching criteria.")
            return []

        # 2. Score Candidates (Deterministic Scoring)
        scored_candidates = self._score_candidates(candidates, intent)
        
        # 3. Select Tracks (Weighted/Deterministic Selection)
        selected_tracks = self._select_tracks(scored_candidates, config, rng)
        
        # 4. Apply Flow (Ordering)
        ordered_tracks = self._apply_flow(selected_tracks, intent.get("flow", "random"), rng)
        
        # Extract paths for file writing, IDs for return logic
        track_paths = [t['path'] for t in ordered_tracks]
        track_ids = [t['id'] for t in ordered_tracks]
        
        if output_path:
            self._write_m3u(track_paths, output_path)
            
        logger.info(f"Playlist generated with {len(track_ids)} tracks.")
        return track_ids

    def _query_candidates(self, intent: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Constructs and executes a SQL query based on HARD constraints.
        Soft constraints (like specific BPM targets) are handled during scoring.
        """
        query = "SELECT id, path, artist, title, genre, bpm, duration, year FROM tracks WHERE 1=1"
        params = []

        # Strict Genre Filtering (OR logic)
        genres = intent.get("genres", [])
        if genres:
            genre_clauses = []
            for g in genres:
                genre_clauses.append("genre LIKE ?")
                params.append(f"%{g}%")
            if genre_clauses:
                query += " AND (" + " OR ".join(genre_clauses) + ")"

        # Hard BPM Range (if specified)
        bpm_range = intent.get("bpm_range")
        if bpm_range:
            min_bpm = bpm_range.get("min", 0)
            max_bpm = bpm_range.get("max", 999)
            # Graceful degradation logic: 
            # If BPM is missing (0), we might exclude it effectively here.
            # To include un-analyzed tracks (0 BPM), we would need: (bpm BETWEEN ? AND ? OR bpm = 0)
            # For now, following 'strict' interpretation of range.
            query += " AND bpm BETWEEN ? AND ?"
            params.extend([min_bpm, max_bpm])

        query += " LIMIT 5000"  # Safety limit

        results = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(query, params)
                rows = cursor.fetchall()
                for row in rows:
                    results.append(dict(row))
        except sqlite3.Error as e:
            logger.error(f"Database query failed: {e}")
        
        logger.info(f"Found {len(results)} candidates from DB.")
        return results

    def _score_candidates(self, candidates: List[Dict[str, Any]], intent: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Assigns a score to each candidate based on intent match.
        Higher score = better match.
        """
        scored = []
        
        # Pre-process intent targets
        target_year_bias = intent.get("year_bias")
        artist_focus = set(a.lower() for a in intent.get("artist_focus", []))
        
        # BPM Target for scoring (midpoint of range or specific target)
        target_bpm = None
        if "bpm_range" in intent:
            target_bpm = (intent["bpm_range"]["min"] + intent["bpm_range"]["max"]) / 2
        
        for track in candidates:
            score = 1.0  # Base score
            
            # --- Year Scoring ---
            year = track['year']
            if year:
                if target_year_bias == "80s" and 1980 <= year <= 1989:
                    score += 5.0
                elif target_year_bias == "90s" and 1990 <= year <= 1999:
                    score += 5.0
                elif target_year_bias == "00s" and 2000 <= year <= 2009:
                    score += 5.0
                elif target_year_bias == "latest":
                    # Boost recent years. Normalize roughly (year - 2000)/5
                    score += max(0, (year - 2010) * 0.2)
                elif target_year_bias == "oldest":
                    score += max(0, (2000 - year) * 0.2)

            # --- Artist Scoring ---
            artist = (track['artist'] or "").lower()
            if artist:
                # Direct match check
                if artist in artist_focus:
                    score += 10.0
                # Partial match check
                elif any(focus in artist for focus in artist_focus):
                    score += 5.0

            # --- BPM Proximity Scoring ---
            bpm = track['bpm'] or 0
            if target_bpm and bpm > 0:
                dist = abs(bpm - target_bpm)
                # Boost if within 10% of target
                if dist < (target_bpm * 0.1):
                    score += 3.0
                elif dist < (target_bpm * 0.2):
                    score += 1.0

            # Clone track dict and add score
            t_copy = track.copy()
            t_copy['_score'] = score
            scored.append(t_copy)

        # Sort by score descending (Determinism Step A)
        # Secondary sort by ID to ensure stable sort even with equal scores
        scored.sort(key=lambda x: (x['_score'], x['id']), reverse=True)
        
        return scored

    def _select_tracks(
        self, 
        candidates: List[Dict[str, Any]], 
        config: PlaylistConfig, 
        rng: random.Random
    ) -> List[Dict[str, Any]]:
        """
        Selects tracks to fill duration, respecting deduplication rules.
        Uses the provided RNG for any random decisions.
        """
        selected: List[Dict[str, Any]] = []
        current_duration = 0.0
        target_duration_sec = config.target_duration_minutes * 60
        
        artist_counts: Dict[str, int] = {}
        # Track history for distance enforcement: list of artists in order
        artist_history: List[str] = [] 

        # Candidate pool strategy:
        # Instead of strictly taking top N, we take top N*Factor to get a "Quality Pool"
        # and then shuffle that pool to add variety while maintaining quality.
        pool_size = min(len(candidates), 200)  # Top 200 matches
        pool = candidates[:pool_size]
        
        # Shuffle the quality pool deterministically (Determinism Step B)
        rng.shuffle(pool)
        
        # Fallback pool (we might need more if strict rules deplete the top pool)
        remaining = candidates[pool_size:]
        
        def attempt_add(track_list):
            nonlocal current_duration
            accepted_from_list = []
            
            for track in track_list:
                if current_duration >= target_duration_sec:
                    return accepted_from_list # Stop if full

                artist = track['artist'] or "Unknown"
                
                # Rule 1: Max tracks per artist
                if artist_counts.get(artist, 0) >= config.max_tracks_per_artist:
                    continue

                # Rule 2: Min track distance
                # Check the last 'min_track_distance' tracks
                recent_artists = artist_history[-config.min_track_distance:]
                if artist in recent_artists:
                    continue

                # Accept Track
                selected.append(track)
                accepted_from_list.append(track)
                current_duration += (track['duration'] or 0)
                
                artist_counts[artist] = artist_counts.get(artist, 0) + 1
                artist_history.append(artist)
            
            return accepted_from_list

        # Try to fill from Top Pool first
        attempt_add(pool)
        
        # If still need time, fill from remaining (sorted by score still)
        if current_duration < target_duration_sec:
            attempt_add(remaining)

        logger.info(f"Selected {len(selected)} tracks. Total Duration: {current_duration/60:.2f} min")
        return selected

    def _apply_flow(
        self, 
        tracks: List[Dict[str, Any]], 
        flow: str, 
        rng: random.Random
    ) -> List[Dict[str, Any]]:
        """
        Reorders the selected tracks based on flow pattern.
        """
        if not tracks:
            return []

        # Sort based on pure BPM (treating 0/None as 0 for safety)
        def get_bpm(t):
            return t.get('bpm') or 0

        if flow == "ramp_up":
            return sorted(tracks, key=get_bpm)
        
        elif flow == "ramp_down":
            return sorted(tracks, key=get_bpm, reverse=True)
        
        elif flow == "mountain":
            # Sort full list by BPM
            sorted_tracks = sorted(tracks, key=get_bpm)
            mid = len(sorted_tracks) // 2
            # Interleave logic or simple split?
            # Simple mountain: Low -> High (first half), High -> Low (second half)
            # Actually mountain usually means start low, peak in middle, end low.
            # Easiest: take sorted, split, reverse second half? 
            # No, that puts high bpm at ends.
            # Correct: [Low...Mid...High...Mid...Low]
            # Let's do a simple approach: 
            # 1. Sort ascending.
            # 2. Take evens for left side, odds for right side (reversed).
            # [1,2,3,4,5] -> Evens [1,3,5], Odds [2,4] -> [1,3,5,4,2]. Peak is 5.
            left = sorted_tracks[0::2]
            right = sorted_tracks[1::2]
            return left + right[::-1]

        elif flow == "consistent":
            # Try to keep BPM stable? Or simplistic: just sort by BPM to minimize jumps
            # But 'consistent' might just mean 'don't shuffle'.
            # We'll treat it as 'sort by BPM' to be smooth.
            return sorted(tracks, key=get_bpm)

        else: # "random"
            # Deterministic shuffle
            # Create a copy to not mutate original if that matters (it lists ref dicts, copying list is safe)
            shuffled = list(tracks)
            rng.shuffle(shuffled)
            return shuffled

    def _write_m3u(self, paths: List[str], output_path: str):
        """
        Writes absolute paths to an .m3u8 file (UTF-8).
        """
        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write("#EXTM3U\n")
                for p in paths:
                    f.write(f"{p}\n")
            logger.info(f"Playlist saved to {output_path}")
        except IOError as e:
            logger.error(f"Failed to write playlist: {e}")

if __name__ == "__main__":
    # Self-test if run directly
    logging.basicConfig(level=logging.INFO)
    engine = PlaylistEngine()
    
    # Mock data test
    test_intent = {
        "genres": ["Rock"],
        "duration_minutes": 30,
        "flow": "random",
        "bpm_range": {"min": 0, "max": 200},
        "year_bias": "90s"
    }
    
    # Run with Seed 42
    print("--- Run 1 (Seed 42) ---")
    ids1 = engine.generate_playlist(test_intent, seed=42)
    
    # Run again with Seed 42 (Should be identical)
    print("--- Run 2 (Seed 42) ---")
    ids2 = engine.generate_playlist(test_intent, seed=42)
    
    if ids1 == ids2:
        print("SUCCESS: Deterministic output verified.")
    else:
        print("FAILURE: Output differed between identical runs.")

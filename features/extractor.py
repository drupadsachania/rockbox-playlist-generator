import os
import sqlite3
import logging
import time
from typing import Dict, Any, List, Optional, Tuple

import librosa
import numpy as np

# Configure logging
logger = logging.getLogger(__name__)

DB_NAME = "library.db"

class FeatureExtractor:
    """
    Computes musical features (BPM, Energy, Loudness, Brightness) 
    from local audio files using librosa.
    """

    def __init__(self, db_path: str = DB_NAME):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Initialize the audio_features table if it doesn't exist."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS audio_features (
                        track_id TEXT PRIMARY KEY,
                        bpm REAL,
                        rms_energy REAL,
                        loudness_db REAL,
                        brightness REAL,
                        source TEXT DEFAULT 'local',
                        extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY(track_id) REFERENCES tracks(id)
                    )
                """)
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Failed to initialize audio_features table: {e}")
            raise

    def process_unextracted_tracks(self, batch_size: int = 50):
        """
        Finds tracks that haven't been processed yet and analyzes them in a batch.
        """
        query = """
            SELECT t.id, t.path 
            FROM tracks t
            LEFT JOIN audio_features f ON t.id = f.track_id
            WHERE f.track_id IS NULL
            LIMIT ?
        """
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(query, (batch_size,))
                tracks = cursor.fetchall()
                
                if not tracks:
                    logger.info("No new tracks to process for feature extraction.")
                    return

                logger.info(f"Found {len(tracks)} tracks to analyze.")
                
                for track in tracks:
                    track_id = track['id']
                    file_path = track['path']
                    
                    if not os.path.exists(file_path):
                        logger.warning(f"File not found, skipping: {file_path}")
                        # Insert empty record to mark as 'attempted' but failed
                        self._save_features(track_id, None)
                        continue

                    logger.info(f"Analyzing [{track_id[:8]}] {os.path.basename(file_path)}")
                    features = self._analyze_file(file_path)
                    
                    if features:
                        self._save_features(track_id, features)
                    else:
                        # Mark as processed with nulls if analysis failed to prevent retries
                        self._save_features(track_id, None)

        except Exception as e:
            logger.error(f"Error during batch processing: {e}")

    def _analyze_file(self, file_path: str) -> Optional[Dict[str, float]]:
        """
        Extracts features from a single file using librosa.
        Optimized for memory and speed (mono, downsampled, 90s limit).
        """
        try:
            # 1. Load audio (Mono, 22050Hz, first 90s)
            y, sr = librosa.load(file_path, sr=22050, mono=True, duration=90.0)
            
            if len(y) == 0:
                logger.warning(f"Empty audio data for {file_path}")
                return None

            # 2. Compute BPM (Tempo)
            # Standard onset strength based tempo estimation
            onset_env = librosa.onset.onset_strength(y=y, sr=sr)
            tempo, _ = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr)
            
            # 3. Compute RMS Energy (Intensity)
            # Root Mean Square energy per frame, then averaged across the window
            rms = librosa.feature.rms(y=y)[0]
            avg_rms = float(np.mean(rms))

            # 4. Compute Loudness (dB)
            # Technically 'loudness' is complex (LUFS), but RMS converted to dB FS is a reliable proxy
            # We add a small epsilon to avoid log(0)
            eps = 1e-6
            loudness_db = float(20 * np.log10(avg_rms + eps))

            # 5. Compute Brightness (Spectral Centroid)
            # Higher centroid = 'brighter' or 'sharper' sound
            spec_centroid = librosa.feature.spectral_centroid(y=y, sr=sr)[0]
            avg_brightness = float(np.mean(spec_centroid))

            return {
                'bpm': float(tempo),
                'rms_energy': avg_rms,
                'loudness_db': loudness_db,
                'brightness': avg_brightness
            }

        except Exception as e:
            logger.warning(f"Librosa analysis failed for {file_path}: {e}")
            return None

    def _save_features(self, track_id: str, features: Optional[Dict[str, float]]):
        """Saves or updates feature record in SQLite."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                if features:
                    cursor.execute("""
                        INSERT OR REPLACE INTO audio_features 
                        (track_id, bpm, rms_energy, loudness_db, brightness, source, extracted_at)
                        VALUES (?, ?, ?, ?, ?, 'local', CURRENT_TIMESTAMP)
                    """, (
                        track_id,
                        features['bpm'],
                        features['rms_energy'],
                        features['loudness_db'],
                        features['brightness']
                    ))
                else:
                    # Record failure as NULL values to avoid infinite retries
                    cursor.execute("""
                        INSERT OR REPLACE INTO audio_features 
                        (track_id, bpm, rms_energy, loudness_db, brightness, source, extracted_at)
                        VALUES (?, NULL, NULL, NULL, NULL, 'failed', CURRENT_TIMESTAMP)
                    """, (track_id,))
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f"SQL Error saving features for {track_id}: {e}")

if __name__ == "__main__":
    # Standard CLI-style runner for this module
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    import sys
    batch = 50
    if len(sys.argv) > 1:
        try:
            batch = int(sys.argv[1])
        except ValueError:
            pass
            
    extractor = FeatureExtractor()
    start_time = time.time()
    extractor.process_unextracted_tracks(batch_size=batch)
    elapsed = time.time() - start_time
    logger.info(f"Feature extraction batch complete in {elapsed:.2f}s")

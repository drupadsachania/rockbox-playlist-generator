import unittest
import os
import sqlite3
import json
import tempfile
import sys
from unittest.mock import MagicMock, patch

# Mock mutagen before importing indexer
sys.modules['mutagen'] = MagicMock()
sys.modules['mutagen.mp3'] = MagicMock()
sys.modules['mutagen.easyid3'] = MagicMock()

from indexer import Indexer
from playlist_engine import PlaylistEngine
from llm_adapter import OllamaAdapter

class TestRockboxGenerator(unittest.TestCase):

    def setUp(self):
        # Create a temporary database
        self.db_fd, self.db_path = tempfile.mkstemp()
        self.conn = sqlite3.connect(self.db_path)
        self.cursor = self.conn.cursor()
        
        # Initialize tables via Indexer (reusing its logic)
        self.indexer = Indexer(db_path=self.db_path)

    def tearDown(self):
        self.conn.close()
        try:
            os.close(self.db_fd)
            os.unlink(self.db_path)
        except OSError:
            pass

    def test_indexer_schema(self):
        """Verify the indexer creates the correct schema."""
        self.cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='tracks'")
        self.assertTrue(self.cursor.fetchone(), "Tracks table not created")
        
        # Check columns
        self.cursor.execute("PRAGMA table_info(tracks)")
        columns = {row[1] for row in self.cursor.fetchall()}
        expected = {'id', 'path', 'artist', 'album', 'title', 'genre', 'year', 'bpm', 'duration', 'last_indexed'}
        self.assertTrue(expected.issubset(columns), f"Missing columns. Found: {columns}")

    def test_playlist_engine_logic(self):
        """Verify playlist engine deterministic logic with mock data."""
        # Insert mock data
        mock_data = [
            ("1", "/music/rock1.mp3", "Artist A", "Album 1", "Rock Song", "Rock", 2000, 120, 180.0),
            ("2", "/music/pop1.mp3", "Artist B", "Album 2", "Pop Song", "Pop", 2020, 100, 200.0),
            ("3", "/music/rock2.mp3", "Artist A", "Album 1", "Another Rock", "Rock", 2005, 130, 180.0),
            ("4", "/music/jazz1.mp3", "Artist C", "Album 3", "Jazz Tune", "Jazz", 1990, 90, 300.0),
        ]
        self.cursor.executemany("""
            INSERT INTO tracks (id, path, artist, album, title, genre, year, bpm, duration)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, mock_data)
        self.conn.commit()

        engine = PlaylistEngine(db_path=self.db_path)

        # Case 1: Filter by Genre
        intent = {"genres": ["Rock"], "duration_minutes": 60}
        playlist = engine.generate_playlist(intent)
        self.assertEqual(len(playlist), 2, "Should find 2 Rock songs")
        self.assertIn("/music/rock1.mp3", playlist)
        self.assertIn("/music/rock2.mp3", playlist)

        # Case 2: Filter by BPM
        intent_bpm = {"bpm_range": {"min": 110, "max": 140}}
        playlist_bpm = engine.generate_playlist(intent_bpm)
        self.assertEqual(len(playlist_bpm), 2, "Should find 2 songs in BPM range (120, 130)")

        # Case 3: Duration Cap
        # Set duration to 3 mins (180s). Should only pick 1 song roughly.
        intent_dur = {"duration_minutes": 3} 
        playlist_dur = engine.generate_playlist(intent_dur)
        # Depending on sort, it might pick one. Logic breaks if it picks partial, but let's see.
        # 180s is exactly 3 mins.
        self.assertLessEqual(len(playlist_dur), 2, "Should not exceed duration excessively")

    @patch('requests.post')
    def test_llm_adapter_structure(self, mock_post):
        """Verify LLM Adapter parses JSON response correctly."""
        adapter = OllamaAdapter()
        
        # Mock successful Ollama response
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "response": '{"mood": "happy", "genres": ["Pop"]}'
        }
        mock_post.return_value = mock_response

        schema = {} # Empty schema for this test
        result = adapter.generate_intent("Make me happy", schema)
        
        self.assertIsNotNone(result)
        self.assertEqual(result['mood'], 'happy')
        self.assertEqual(result['genres'], ['Pop'])

if __name__ == '__main__':
    unittest.main()

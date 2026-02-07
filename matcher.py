import re
from typing import List, Tuple, Optional
from rapidfuzz import fuzz
from rockbox_structs import RemoteTrack

class TrackMatcher:
    def __init__(self, min_score: float = 75.0, duration_tolerance_sec: int = 5):
        self.min_score = min_score
        self.duration_tolerance_sec = duration_tolerance_sec

    def normalize(self, text: str) -> str:
        if not text: return ""
        clean = re.sub(r'[^a-zA-Z0-9\s]', '', text)
        return clean.lower().strip()

    def calculate_score(self, local_artist: str, local_title: str, local_duration_ms: int, 
                        remote: RemoteTrack) -> float:
        l_artist = self.normalize(local_artist)
        l_title = self.normalize(local_title)
        r_artist = self.normalize(remote.artist)
        r_title = self.normalize(remote.title)

        artist_score = fuzz.ratio(l_artist, r_artist)
        title_score = fuzz.ratio(l_title, r_title)
        
        duration_delta = abs(local_duration_ms - remote.duration_ms) / 1000.0
        duration_penalty = 0
        if duration_delta > self.duration_tolerance_sec:
            duration_penalty = min(50, (duration_delta - self.duration_tolerance_sec) * 5)

        base_score = (artist_score * 0.4) + (title_score * 0.6)
        return max(0.0, base_score - duration_penalty)

    def pick_best(self, local_artist: str, local_title: str, local_duration_ms: int, 
                  candidates: List[RemoteTrack]) -> Tuple[Optional[RemoteTrack], float]:
        best_match, best_score = None, 0.0
        for candidate in candidates:
            score = self.calculate_score(local_artist, local_title, local_duration_ms, candidate)
            if score > best_score:
                best_score, best_match = score, candidate
        return (best_match, best_score) if best_score >= self.min_score else (None, best_score)

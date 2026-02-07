from typing import Optional, Tuple
from spotify_client import SpotifyClient
from matcher import TrackMatcher
from rockbox_structs import RemoteTrack, EnrichedMetadata

class SpotifyEnricher:
    def __init__(self, client: SpotifyClient, matcher: TrackMatcher):
        self.client = client
        self.matcher = matcher

    def find_and_enrich(self, artist: str, title: str, duration_ms: int) -> Tuple[Optional[RemoteTrack], Optional[EnrichedMetadata], float]:
        raw_candidates = self.client.search_tracks(artist, title)
        if not raw_candidates:
            return None, None, 0.0

        candidates = [RemoteTrack(
            provider="spotify",
            id=c['uri'],
            artist=c['artists'][0]['name'],
            title=c['name'],
            duration_ms=c['duration_ms'],
            album=c.get('album', {}).get('name')
        ) for c in raw_candidates]

        best_match, score = self.matcher.pick_best(artist, title, duration_ms, candidates)
        if not best_match:
            return None, None, score

        raw_features = self.client.get_audio_features([best_match.id])
        if not raw_features or not raw_features[0]:
            return best_match, None, score
        
        f = raw_features[0]
        enriched = EnrichedMetadata(
            bpm=f.get('tempo', 0.0),
            energy=f.get('energy', 0.0),
            valence=f.get('valence', 0.0),
            danceability=f.get('danceability', 0.0),
            acousticness=f.get('acousticness', 0.0)
        )
        return best_match, enriched, score

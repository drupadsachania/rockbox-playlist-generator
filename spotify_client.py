import spotipy
from spotipy.oauth2 import SpotifyClientCredentials
from abc import ABC, abstractmethod
from typing import Optional, List, Dict, Any

class SpotifyAuthProvider(ABC):
    @abstractmethod
    def get_auth_manager(self) -> SpotifyClientCredentials:
        pass

class AnonymousSpotifyProvider(SpotifyAuthProvider):
    def __init__(self):
        self.client_id = "5f573c9620494bae87890c0f08a60293"
        self.client_secret = "212476d9b0f3472eaa762d90b19b0ba8"

    def get_auth_manager(self) -> SpotifyClientCredentials:
        return SpotifyClientCredentials(
            client_id=self.client_id,
            client_secret=self.client_secret
        )

class SpotifyClient:
    def __init__(self, auth_provider: SpotifyAuthProvider):
        # Configure spotipy with zero retries to handle 429s ourselves
        # appropriately per Guardrail 4 (Fail closed)
        self.sp = spotipy.Spotify(
            auth_manager=auth_provider.get_auth_manager(),
            requests_timeout=10,
            retries=0  # Disable internal retries so we can fail fast
        )
        self.hit_count = 0
        self.is_blocked = False

    def _handle_exception(self, e: Exception):
        """Detects if we've been heavily throttled (e.g. 24h block)."""
        if isinstance(e, spotipy.exceptions.SpotifyException) and e.http_status == 429:
            # Check for Retry-After header
            retry_after = int(e.headers.get("Retry-After", 0))
            if retry_after > 60:
                print(f"\n[CRITICAL] Spotify blocked for {retry_after}s. Entering FAIL-CLOSED state.")
                self.is_blocked = True
        else:
            print(f"Spotify API error: {e}")

    def search_tracks(self, artist: str, title: str, limit: int = 5) -> List[Dict[str, Any]]:
        if self.is_blocked:
            return []
            
        query = f"artist:\"{artist}\" track:\"{title}\""
        try:
            results = self.sp.search(q=query, limit=limit, type='track')
            self.hit_count += 1
            return results.get('tracks', {}).get('items', [])
        except Exception as e:
            self._handle_exception(e)
            return []

    def get_audio_features(self, spotify_ids: List[str]) -> List[Optional[Dict[str, Any]]]:
        if self.is_blocked:
            return [None] * len(spotify_ids)
            
        try:
            results = self.sp.audio_features(spotify_ids)
            self.hit_count += 1
            return results
        except Exception as e:
            self._handle_exception(e)
            return [None] * len(spotify_ids)


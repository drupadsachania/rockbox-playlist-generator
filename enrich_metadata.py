import sys
from rockbox_cache import RockboxCache
from spotify_client import AnonymousSpotifyProvider, SpotifyClient
from matcher import TrackMatcher
from spotify_enricher import SpotifyEnricher
import sqlite3
import time

def run_enrichment(db_path: str = "rockbox_cache.db", limit: int = 10, min_confidence: float = 80.0):
    cache = RockboxCache(db_path)
    
    # 1. Setup (Guardrails 1, 2, 3)
    provider = AnonymousSpotifyProvider()
    client = SpotifyClient(provider)
    matcher = TrackMatcher(min_score=min_confidence)
    enricher = SpotifyEnricher(client, matcher)
    
    # 2. Fetch tracks needing enrichment
    tracks = cache.get_tracks_needing_enrichment(limit=limit)
    
    if not tracks:
        print("No tracks need enrichment.")
        return

    print(f"Enriching {len(tracks)} tracks from {db_path}...")
    
    results = []
    success_count = 0
    
    for t in tracks:
        print(f"Processing: {t['artist']} - {t['title']}...", end=" ", flush=True)
        
        try:
            best_match, features, score = enricher.find_and_enrich(
                t['artist'], t['title'], t['duration']
            )
            
            if client.is_blocked:
                print("\n[ABORT] Heavy rate limit detected. Aborting session.")
                break

            if best_match and features:

                results.append({
                    'track_id': t['id'],
                    'provider': 'spotify',
                    'provider_track_id': best_match.id,
                    'bpm': features.bpm,
                    'energy': features.energy,
                    'valence': features.valence,
                    'danceability': features.danceability,
                    'acousticness': features.acousticness,
                    'era': features.era,
                    'confidence': score
                })
                success_count += 1
                print(f"MATCH ({score:.1f}%)")
            elif best_match:
                print(f"MATCHED BUT NO FEATURES ({score:.1f}%)")
            else:
                print(f"NO MATCH ({score:.1f}%)")
                
        except Exception as e:
            # Guardrail 4: Log and continue
            print(f"FAILED: {e}")
            continue
            
    # 3. Save findings
    if results:
        cache.save_enriched_metadata(results)
        print(f"\nFinalized: {success_count}/{len(tracks)} tracks enriched successfully.")
    else:
        print("\nNo metadata was saved (0 matches).")

if __name__ == "__main__":
    # Command line args could be added here later (argparse)
    run_enrichment(limit=5)
    
    # Show summary
    cache = RockboxCache("rockbox_cache.db")
    stats = cache.get_stats()
    print(f"Overall Coverage: {stats['coverage']:.1f}% ({stats['enriched']}/{stats['total']})")

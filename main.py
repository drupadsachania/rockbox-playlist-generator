import argparse
import json
import logging
import os
import sys

from indexer import Indexer
from features import FeatureExtractor
from llm_adapter import OllamaAdapter
from playlist_engine import PlaylistEngine

# Setup basic logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# Constants
DEFAULT_DB = "library.db"
DEFAULT_SCHEMA = "intent_schema.json"

def load_schema(schema_path: str):
    try:
        with open(schema_path, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error(f"Schema file not found at {schema_path}")
        sys.exit(1)
    except json.JSONDecodeError:
        logger.error(f"Invalid JSON in schema file at {schema_path}")
        sys.exit(1)

def do_scan(args):
    """Handle the scan command."""
    if not os.path.isdir(args.directory):
        logger.error(f"Directory not found: {args.directory}")
        return

    indexer = Indexer(db_path=args.db)
    indexer.scan_directory(args.directory)

def do_analyze(args):
    """Handle the analyze command for feature extraction."""
    extractor = FeatureExtractor(db_path=args.db)
    extractor.process_unextracted_tracks(batch_size=args.batch)

def do_enrich(args):
    """Handle the enrich command for Spotify metadata."""
    from enrich_metadata import run_enrichment
    run_enrichment(db_path=args.db, limit=args.limit)

def do_generate(args):
    """Handle the generate command."""
    schema = load_schema(args.schema)
    adapter = OllamaAdapter(model=args.model, base_url=args.url)
    intent = adapter.generate_intent(args.prompt, schema)

    if not intent:
        logger.error("Failed to generate intent from prompt.")
        return

    logger.info(f"Generated Intent: {json.dumps(intent, indent=2)}")
    engine = PlaylistEngine(db_path=args.db)
    tracks = engine.generate_playlist(intent, output_path=args.output)

    if not tracks:
        logger.warning("No tracks matched the criteria.")
    else:
        print(f"Playlist generated with {len(tracks)} tracks.")
        if args.output:
            print(f"Saved to: {args.output}")

def main():
    parser = argparse.ArgumentParser(description="Rockbox Playlist Generator CLI")
    parser.add_argument("--db", default="rockbox_cache.db", help="Path to SQLite database")
    
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Scan Command
    scan_parser = subparsers.add_parser("scan", help="Index a music directory (Metadata only)")
    scan_parser.add_argument("directory", help="Path to music directory")

    # Analyze Command
    analyze_parser = subparsers.add_parser("analyze", help="Extract audio features (BPM, Energy, etc.)")
    analyze_parser.add_argument("--batch", type=int, default=50, help="Number of tracks to process in this batch")

    # Enrich Command
    enrich_parser = subparsers.add_parser("enrich", help="Enrich metadata via Spotify (Anonymous)")
    enrich_parser.add_argument("--limit", type=int, default=10, help="Number of tracks to enrich")

    # Generate Command
    gen_parser = subparsers.add_parser("generate", help="Generate a playlist from a prompt")
    gen_parser.add_argument("prompt", help="Natural language prompt")
    gen_parser.add_argument("--output", "-o", help="Output .m3u8 file path")
    gen_parser.add_argument("--model", default="llama3", help="Ollama model name")
    gen_parser.add_argument("--url", default="http://localhost:11434", help="Ollama Base URL")
    gen_parser.add_argument("--schema", default=DEFAULT_SCHEMA, help="Path to intent schema JSON")

    args = parser.parse_args()

    if args.command == "scan":
        do_scan(args)
    elif args.command == "analyze":
        do_analyze(args)
    elif args.command == "enrich":
        do_enrich(args)
    elif args.command == "generate":
        do_generate(args)

if __name__ == "__main__":
    main()

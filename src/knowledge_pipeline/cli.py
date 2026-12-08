import sys
import argparse
from pathlib import Path

from . import config
from .sources.hermes import HermesExporter
from .sources.lumo import LumoExporter
from .sources.cline import ClineExporter
from .sources.takeout import TakeoutExporter


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Unified Chat-Archive Pipeline. Run exporters to canonicalize chat data."
    )
    parser.add_argument(
        "source",
        nargs="?",
        choices=["hermes", "lumo", "cline", "takeout", "brain", "all"],
        default="all",
        help="Source to export (default: all). 'brain' extracts facts from the canonical archive."
    )

    parser.add_argument("--full", action="store_true", help="Force full backfill for all active exporters")
    parser.add_argument("--out", type=Path, help="Override output directory for the specific exporter")
    parser.add_argument("--db", type=Path, help="Override DB path for Hermes")
    parser.add_argument("--in", dest="input_dir", type=Path, help="Override input directory")
    parser.add_argument("--gap", type=float, help="Override gap minutes for Takeout")
    parser.add_argument("--model", default="mimo-v2.6-pro", help="Model for the brain fact extractor")
    parser.add_argument("--limit", type=int, help="Max conversations to extract (brain only)")

    args = parser.parse_args()

    sources_to_run = ["hermes", "lumo", "cline", "takeout"] if args.source == "all" else [args.source]

    for source in sources_to_run:
        print(f"\n>>> Running exporter: {source}")
        try:
            if source == "hermes":
                out = args.out or config.HERMES["out_dir"]
                db = args.db or config.HERMES["db_path"]
                exporter = HermesExporter(db_path=db, output_dir=out)
                processed, skipped = exporter.run(full_mode=args.full)
            elif source == "lumo":
                out = args.out or config.LUMO["out_dir"]
                inp = args.input_dir or config.LUMO["in_dir"]
                exporter = LumoExporter(input_dir=inp, output_dir=out)
                processed, skipped = exporter.run(full_mode=args.full)
            elif source == "cline":
                out = args.out or config.CLINE["out_dir"]
                inp = args.input_dir or config.CLINE["in_dir"]
                exporter = ClineExporter(input_dir=inp, output_dir=out)
                processed, skipped = exporter.run(full_mode=args.full)
            elif source == "takeout":
                out = args.out or config.TAKEOUT["out_dir"]
                inp = args.input_dir or config.TAKEOUT["in_path"]
                gap = args.gap if args.gap is not None else config.TAKEOUT["gap_minutes"]
                exporter = TakeoutExporter(input_path=inp, output_dir=out, gap_minutes=gap)
                processed, skipped = exporter.run(full_mode=args.full)
            elif source == "brain":
                from .memory.ingest import load_conversations
                from .memory.runner import run_brain
                from .memory.llm import LLMClient
                from .memory.factstore import FactStore
                from .memory.store import EventStore

                root = args.input_dir or config.CANONICAL_ROOT
                client = LLMClient()
                fact_store = FactStore()
                event_store = EventStore()
                try:
                    processed, skipped = run_brain(
                        load_conversations(root=root),
                        client=client,
                        fact_store=fact_store,
                        event_store=event_store,
                        model=args.model,
                        limit=args.limit,
                    )
                finally:
                    fact_store.close()
                    client.close()
            else:
                print(f"Unsupported source: {source}")
                continue

            print(f"Done. Processed: {processed}, Skipped: {skipped}")

        except Exception as e:
            print(f"Error during {source} export: {e}", file=sys.stderr)
            continue


if __name__ == "__main__":
    main()

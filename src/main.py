import os
import sys
from pathlib import Path

# This block ensures that the 'src' directory is in the python path
# regardless of how the script is launched (e.g., via IDE 'Play' button).
current_file = Path(__file__).resolve()
src_path = current_file.parent
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

import argparse

# Import from the flattened layout
import config
from hermes_exporter import HermesExporter
from lumo_exporter import LumoExporter
from cline_exporter import ClineExporter
from takeout_exporter import TakeoutExporter


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Unified Chat-Archive Pipeline. Run exporters to canonicalize chat data."
    )
    # source is now optional; if omitted, it defaults to 'all'
    parser.add_argument(
        "source", 
        nargs="?", 
        choices=["hermes", "lumo", "cline", "takeout", "all"], 
        default="all",
        help="Source to export (default: all)"
    )
    
    parser.add_argument("--full", action="store_true", help="Force full backfill for all active exporters")
    parser.add_argument("--out", type=Path, help="Override output directory for the specific exporter")
    parser.add_argument("--db", type=Path, help="Override DB path for Hermes")
    parser.add_argument("--in", dest="input_dir", type=Path, help="Override input directory")
    parser.add_argument("--gap", type=float, help="Override gap minutes for Takeout")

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
            else:
                print(f"Unsupported source: {source}")
                continue

            print(f"Done. Processed: {processed}, Skipped: {skipped}")

        except Exception as e:
            print(f"Error during {source} export: {e}", file=sys.stderr)
            continue


if __name__ == "__main__":
    main()

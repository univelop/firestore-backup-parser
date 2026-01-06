#!/usr/bin/env python3
"""
Example script to parse Firestore backup records and flatten them to JSON.

This is a development/example script. For production use, use the main CLI tool:
    firestore-backup-parser <backup_folder> <path_prefix>
"""

import json
from pathlib import Path

import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from firestore_backup_parser.flatten_logic import process_record
from firestore_backup_parser.leveldb_parser import parse_leveldb_log
from firestore_backup_parser.path_extractor import path_matches_prefix

# Configuration: Set to True to save binary protobuf data to output directory
SAVE_BINARY_PROTOBUF = False


def main():
    """Main function to process example files."""
    script_dir = Path(__file__).parent.resolve()
    project_root = script_dir.parent

    # Example: Update these paths to point to your actual backup files
    example_files = {
        "test": project_root / "path" / "to" / "your" / "backup" / "output-1678",
    }

    results = {}

    for name, file_path in example_files.items():
        if not file_path.exists():
            print(f"Warning: {file_path} does not exist, skipping...")
            continue

        print(f"\n{'=' * 80}")
        print(f"Processing {name} from {file_path.name}")
        print(f"{'=' * 80}")

        # Parse LevelDB log format
        records = parse_leveldb_log(file_path)

        # Match record with specific path (update this to match your data)
        target_path = "collection1/doc1/subcollection1/doc2"
        selected_record = None
        for record in records:
            if path_matches_prefix(record["data"], target_path):
                selected_record = record
                break

        if not selected_record:
            print(f"No record found with path '{target_path}' in {file_path.name}")
            print(f"Available records: {len(list(records))} total")
            continue

        print(
            f"\nSelected record: {selected_record['type']}, {selected_record['length']} bytes"
        )

        # Process the record
        try:
            protobuf_json, flattened_json = process_record(selected_record["data"])

            results[name] = {
                "protobuf_json": protobuf_json,
                "flattened_json": flattened_json,
            }

            print(f"\nProtobuf JSON keys: {list(protobuf_json.keys())}")
            print(
                f"Flattened JSON keys: {list(flattened_json.keys())[:20]}..."
            )  # Show first 20

            # Save to files
            output_dir = script_dir / "output"
            output_dir.mkdir(exist_ok=True)

            protobuf_file = output_dir / f"{name}_protobuf.json"
            flattened_file = output_dir / f"{name}_flattened.json"

            with open(protobuf_file, "w") as f:
                json.dump(protobuf_json, f, indent=2, default=str)

            with open(flattened_file, "w") as f:
                json.dump(flattened_json, f, indent=2, default=str, ensure_ascii=False)

            print(f"Saved protobuf JSON to: {protobuf_file}")
            print(f"Saved flattened JSON to: {flattened_file}")

            # Optionally save binary protobuf data for debugging
            if SAVE_BINARY_PROTOBUF:
                binary_file = output_dir / f"{name}_protobuf.bin"
                with open(binary_file, "wb") as f:
                    f.write(selected_record["data"])
                print(f"Saved binary protobuf to: {binary_file}")

        except Exception as e:
            print(f"Error processing {name}: {e}")
            import traceback

            traceback.print_exc()

    print(f"\n{'=' * 80}")
    print("Processing complete!")
    print(f"{'=' * 80}\n")

    return results


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Script to parse Firestore backup records and flatten them to JSON.
1. Uses leveldb_parser to extract records
2. Parses using protobuf
3. Converts to JSON
4. Flattens the JSON structure
"""

# Debug flag: Set to True to save binary protobuf data to output directory
SAVE_BINARY_PROTOBUF = True

import json
from pathlib import Path

from leveldb_parser import parse_leveldb_log
from flatten_logic import process_record


def main():
    """Main function to process example files."""
    script_dir = Path(__file__).parent.resolve()
    examples_dir = script_dir / "examples"

    example_files = {
        "tile": examples_dir / "tile-output-1460",
        "workspace": examples_dir / "workspace-output-1185",
        "record": examples_dir / "record-row-output-2890",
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

        # Get the first FULL record (or first record if no FULL)
        selected_record = None
        first_record = None
        for record in records:
            # Keep track of the first record in case we don't find a FULL record
            if first_record is None:
                first_record = record

            if record["type"] == "FULL":
                selected_record = record
                break

        if not selected_record:
            if first_record is None:
                print(f"No records found in {file_path.name}")
                continue
            selected_record = first_record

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

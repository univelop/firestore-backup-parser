#!/usr/bin/env python3
"""
Script to parse Firestore backup records from a backup folder and create JSONL files.

Given a backup folder and a path prefix, this script:
1. Finds all LevelDB log files in the backup folder
2. Parses records from each file
3. Filters records that match the given path prefix
4. Groups records by "kind" (first collection in path, e.g., "workspaces", "records")
5. Creates one JSONL file per kind (only if there are matching documents)
"""

import argparse
import json
from pathlib import Path
from typing import Dict, List, TextIO

from leveldb_parser import parse_leveldb_log
from path_extractor import path_matches_prefix, extract_path
from flatten_logic import process_record  # type: ignore


def find_leveldb_log_files(backup_folder: Path) -> List[Path]:
    """Find all LevelDB log files in the backup folder.

    LevelDB log files are typically files without extensions or with specific
    naming patterns. This function searches recursively for potential log files.

    Args:
        backup_folder: Path to the backup folder

    Returns:
        List of paths to potential LevelDB log files
    """
    log_files = []

    # Common patterns for LevelDB log files
    # They might be in subdirectories or have no extension
    for file_path in backup_folder.rglob("*"):
        if file_path.is_file():
            # Skip common non-log files
            if file_path.suffix in [".json", ".txt", ".md", ".py", ".proto"]:
                continue
            # Skip hidden files
            if file_path.name.startswith("."):
                continue
            # Include files without extension or with common log extensions
            if not file_path.suffix or file_path.suffix in [".log", ".ldb"]:
                log_files.append(file_path)

    return sorted(log_files)


def extract_kind_from_path(path: str) -> str:
    """Extract the "kind" (first collection) from a Firestore path.

    Args:
        path: Firestore document path (e.g., "workspaces/dM4l.../records/u1by...")

    Returns:
        The first collection name (e.g., "workspaces") or "unknown" if not found
    """
    if not path:
        return "unknown"

    segments = path.strip("/").split("/")
    if segments:
        return segments[0]
    return "unknown"


def process_backup(backup_folder: Path, path_prefix: str, output_dir: Path):
    """Process a Firestore backup folder and create JSONL files by kind.

    Args:
        backup_folder: Path to the backup folder
        path_prefix: Path prefix to filter records (e.g., "workspaces" or "workspaces/dM4l...")
        output_dir: Directory to write JSONL files
    """
    # Find all LevelDB log files
    log_files = find_leveldb_log_files(backup_folder)

    if not log_files:
        print(f"No LevelDB log files found in {backup_folder}")
        return

    print(f"Found {len(log_files)} potential LevelDB log file(s)")

    # Create output directory
    output_dir.mkdir(parents=True, exist_ok=True)

    # Track open file handles and record counts per kind
    open_files: Dict[str, TextIO] = {}
    record_counts: Dict[str, int] = {}

    total_records = 0
    matching_records = 0

    try:
        # Process each log file
        for log_file in log_files:
            print(f"\nProcessing: {log_file.relative_to(backup_folder)}")

            try:
                # Parse LevelDB log format - iterate directly over generator
                # Don't convert to list to avoid loading all records into memory
                record_count_in_file = 0

                # Process each record from the generator
                # Note: leveldb_parser reconstructs multi-part records (FIRST/MIDDLE/LAST)
                # so we can process all record types, but prioritize FULL records
                for record in parse_leveldb_log(log_file):
                    total_records += 1
                    record_count_in_file += 1

                    # Skip MIDDLE and LAST records (they're part of multi-part records
                    # that have already been reconstructed and yielded as FIRST)
                    if record["type"] in ["MIDDLE", "LAST"]:
                        continue

                    record_data = record["data"]

                    # Check if path matches prefix
                    if not path_matches_prefix(record_data, path_prefix):
                        continue

                    matching_records += 1

                    # Extract path to determine kind
                    path = extract_path(record_data)
                    if path is None:
                        print("  Warning: Could not extract path from matching record")
                        continue

                    kind = extract_kind_from_path(path)

                    # Process the record to get flattened JSON
                    try:
                        _, flattened_json = process_record(record_data)

                        # Open file for this kind if not already open
                        if kind not in open_files:
                            output_file = output_dir / f"{kind}.jsonl"
                            open_files[kind] = open(output_file, "w", encoding="utf-8")
                            record_counts[kind] = 0
                            print(f"  Opened {output_file} for kind '{kind}'")

                        # Write immediately to JSONL file
                        json_line = json.dumps(
                            flattened_json, ensure_ascii=False, default=str
                        )
                        open_files[kind].write(json_line + "\n")
                        record_counts[kind] += 1

                    except Exception as e:
                        print(f"  Error processing record with path '{path}': {e}")
                        continue

                if record_count_in_file > 0:
                    print(f"  Processed {record_count_in_file} record(s) from file")

            except Exception as e:
                print(f"  Error processing file {log_file.name}: {e}")
                import traceback

                traceback.print_exc()
                continue

    finally:
        # Close all open files
        for kind, file_handle in open_files.items():
            file_handle.close()
            output_file = output_dir / f"{kind}.jsonl"
            print(f"  Closed {output_file} ({record_counts[kind]} record(s) written)")

    print(f"\n{'=' * 80}")
    print("Summary:")
    print(f"  Total records processed: {total_records}")
    print(f"  Matching records: {matching_records}")
    if record_counts:
        print(f"  Kinds found: {list(record_counts.keys())}")
        for kind, count in record_counts.items():
            print(f"    {kind}: {count} record(s)")
    else:
        print("  No matching records found")
    print(f"{'=' * 80}\n")


def main():
    """Main function to parse command-line arguments and process backup."""
    parser = argparse.ArgumentParser(
        description="Parse Firestore backup records and create JSONL files by kind"
    )
    parser.add_argument(
        "backup_folder",
        type=str,
        help="Path to the Firestore backup folder (e.g., /path/to/firestore_export)",
    )
    parser.add_argument(
        "path_prefix",
        type=str,
        help="Path prefix to filter records (e.g., 'workspaces' or 'workspaces/dM4l...')",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help="Output directory for JSONL files (default: backup_folder/output)",
    )

    args = parser.parse_args()

    backup_folder = Path(args.backup_folder).resolve()
    if not backup_folder.exists():
        print(f"Error: Backup folder does not exist: {backup_folder}")
        return

    if not backup_folder.is_dir():
        print(f"Error: Backup folder is not a directory: {backup_folder}")
        return

    if args.output:
        output_dir = Path(args.output).resolve()
    else:
        output_dir = backup_folder / "output"

    print(f"Backup folder: {backup_folder}")
    print(f"Path prefix: {args.path_prefix}")
    print(f"Output directory: {output_dir}")
    print()

    process_backup(backup_folder, args.path_prefix, output_dir)


if __name__ == "__main__":
    main()

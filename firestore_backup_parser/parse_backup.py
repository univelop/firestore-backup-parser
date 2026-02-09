#!/usr/bin/env python3
"""
Script to parse Firestore backup records from a backup folder and create JSONL files.

Given a backup folder and a path prefix, this script:
1. Finds all LevelDB log files in the backup folder
2. Parses records from each file
3. Filters records that match the given path prefix
4. Groups records by "kind" (first collection in path, e.g., "collection1", "collection2")
5. Creates one JSONL file per kind (only if there are matching documents)
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, TextIO

from tqdm import tqdm  # type: ignore

try:
    # Try absolute imports (when installed as package)
    from firestore_backup_parser.leveldb_parser import parse_leveldb_log
    from firestore_backup_parser.path_extractor import path_matches_prefix, extract_path
    from firestore_backup_parser.flatten_logic import process_record  # type: ignore
except ImportError:
    # Fall back to relative imports (when run as script)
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
            # Skip hidden files
            if file_path.name.startswith("."):
                continue
            # Include files without extension or with common log extensions
            if not file_path.suffix or file_path.suffix in [".log", ".ldb"]:
                log_files.append(file_path)

    return sorted(log_files)


def is_all_kinds_only(log_files: List[Path]) -> bool:
    """Return True if backup has only all_kinds folder (no per-kind kind_* folders)."""
    has_all_kinds = any("all_kinds" in str(p) for p in log_files)
    has_kind_folders = any(re.search(r"kind_[^/]+", str(p)) for p in log_files)
    return has_all_kinds and not has_kind_folders


def extract_kind_from_file_path(file_path: Path) -> str:
    """Extract the "kind" from a file path containing "kind_[KIND]".

    Args:
        file_path: Path to the log file (e.g., "all_namespaces/kind_collection1/output-1234")

    Returns:
        The kind name (e.g., "collection1") or "unknown" if not found
    """
    path_str = str(file_path)

    # Match "kind_" followed by the kind name (until next "/" or end of string)
    match = re.search(r"kind_([^/]+)", path_str)
    if match:
        return match.group(1)

    return "unknown"


def process_backup(backup_folder: Path, path_prefix: str, output_dir: Path):
    """Process a Firestore backup folder and create JSONL files by kind.

    Args:
        backup_folder: Path to the backup folder
        path_prefix: Path prefix to filter records (e.g., "collection1" or "collection1/doc1")
        output_dir: Directory to write JSONL files
    """
    # Find all LevelDB log files
    log_files = find_leveldb_log_files(backup_folder)

    if not log_files:
        print(f"No LevelDB log files found in {backup_folder}")
        return

    print(f"Found {len(log_files)} potential LevelDB log file(s)")

    all_kinds_mode = is_all_kinds_only(log_files)
    if all_kinds_mode:
        print("The inefficient all_kinds mode is active (no per-kind folders); crawling through all data.")

    # Create output directory
    output_dir.mkdir(parents=True, exist_ok=True)

    # Track open file handles and record counts per kind
    open_files: Dict[str, TextIO] = {}
    record_counts: Dict[str, int] = {}

    total_records = 0
    matching_records = 0

    try:
        # Process each log file with progress bar
        for log_file in tqdm(log_files, desc="Processing files", unit="file"):
            # Extract kind from file path
            kind = extract_kind_from_file_path(log_file)

            if kind == "unknown" and not all_kinds_mode:
                # Skip files where we can't determine the kind (unless in all_kinds mode)
                print(
                    f"Skipping file (unknown kind): {log_file.relative_to(backup_folder)}"
                )
                continue

            try:
                # Parse LevelDB log format - iterate directly over generator
                # Don't convert to list to avoid loading all records into memory
                for record in parse_leveldb_log(log_file):
                    total_records += 1

                    # Skip MIDDLE and LAST records (they're part of multi-part records
                    # that have already been reconstructed and yielded as FIRST)
                    if record["type"] in ["MIDDLE", "LAST"]:
                        continue

                    record_data = record["data"]

                    # Check if path matches prefix
                    if not path_matches_prefix(record_data, path_prefix):
                        continue

                    matching_records += 1

                    # In all_kinds mode, derive kind from document path (first segment)
                    if all_kinds_mode and kind == "unknown":
                        doc_path = extract_path(record_data)
                        output_kind = doc_path.split("/")[0] if doc_path else "unknown"
                    else:
                        output_kind = kind

                    # Process the record to get flattened JSON
                    try:
                        _, flattened_json = process_record(record_data)

                        # Open file for this kind if not already open
                        if output_kind not in open_files:
                            output_file = output_dir / f"{output_kind}.jsonl"
                            open_files[output_kind] = open(output_file, "w", encoding="utf-8")
                            record_counts[output_kind] = 0

                        # Write immediately to JSONL file
                        json_line = json.dumps(
                            flattened_json, ensure_ascii=False, default=str
                        )
                        open_files[output_kind].write(json_line + "\n")
                        record_counts[output_kind] += 1

                    except Exception as e:
                        # Skip records that fail to process
                        print(
                            f"Error processing record in {log_file.relative_to(backup_folder)}: {e}"
                        )
                        continue

            except Exception as e:
                # Skip files that fail to process
                print(
                    f"Error processing file {log_file.relative_to(backup_folder)}: {e}"
                )
                continue

    finally:
        # Close all open files
        for kind, file_handle in open_files.items():
            file_handle.close()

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
        help="Path prefix to filter records (e.g., 'collection1' or 'collection1/doc1')",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help="Output directory for JSONL files (default: backup_folder/output)",
    )

    args = parser.parse_args()

    try:
        backup_folder = Path(args.backup_folder).resolve()
    except Exception as e:
        print(f"Error: Invalid backup folder path: {e}")
        return 1

    if not backup_folder.exists():
        print(f"Error: Backup folder does not exist: {backup_folder}")
        return 1

    if not backup_folder.is_dir():
        print(f"Error: Backup folder is not a directory: {backup_folder}")
        return 1

    if args.output:
        output_dir = Path(args.output).resolve()
    else:
        output_dir = backup_folder / "output"

    print(f"Backup folder: {backup_folder}")
    print(f"Path prefix: {args.path_prefix}")
    print(f"Output directory: {output_dir}")
    print()

    # Check if output directory exists and has files
    if output_dir.exists() and any(output_dir.iterdir()):
        print(
            f"Warning: Output directory '{output_dir}' already exists and contains files."
        )
        response = (
            input(
                "Do you want to clear (delete everything in) the output folder? [y/N]: "
            )
            .strip()
            .lower()
        )

        if response not in ["y", "yes"]:
            print("Aborted. Output directory will not be cleared.")
            return 1

        # Clear the output directory
        print(f"Clearing output directory: {output_dir}")
        try:
            for item in output_dir.iterdir():
                if item.is_file():
                    item.unlink()
                elif item.is_dir():
                    shutil.rmtree(item)
            print("Output directory cleared.\n")
        except Exception as e:
            print(f"Error: Failed to clear output directory: {e}")
            return 1

    try:
        process_backup(backup_folder, args.path_prefix, output_dir)
        return 0
    except KeyboardInterrupt:
        print("\n\nOperation cancelled by user.")
        return 130
    except Exception as e:
        print(f"\nError: An unexpected error occurred: {e}")
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())

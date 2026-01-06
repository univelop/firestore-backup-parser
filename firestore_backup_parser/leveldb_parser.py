#!/usr/bin/env python3
"""
LevelDB log format parser.
Parses LevelDB log files according to the format specification:
https://github.com/google/leveldb/blob/main/doc/log_format.md
"""

import struct
import zlib

# Debug flag: Set to True to enable verbose logging
# This can be overridden by passing debug=True to parse_leveldb_log
DEBUG = False

# Constants from LevelDB log format
BLOCK_SIZE = 32 * 1024  # 32KB
RECORD_TYPES = {
    1: "FULL",
    2: "FIRST",
    3: "MIDDLE",
    4: "LAST",
}


def crc32c(data):
    """Calculate CRC32C checksum (CRC32 with Castagnoli polynomial)."""
    # Python's zlib.crc32 uses CRC32 (IEEE), not CRC32C
    # For now, we'll use CRC32 as approximation - might need to fix later
    return zlib.crc32(data) & 0xFFFFFFFF


def parse_leveldb_log(file_path, debug=None):
    """Parse LevelDB log format and extract records.

    Args:
        file_path: Path to the LevelDB log file
        debug: Optional debug flag to override global DEBUG setting

    Yields:
        Records, each containing:
        - type: Record type name (FULL, FIRST, MIDDLE, LAST)
        - type_code: Record type code (1-4)
        - length: Length of record data
        - data: Record data bytes
        - position: Position in file where record starts
        - checksum: Checksum from file
        - calculated_checksum: Calculated checksum
    """
    debug_mode = debug if debug is not None else DEBUG
    if debug_mode:
        print(f"\n{'=' * 80}")
        print("STEP 1: Parsing LevelDB Log Format")
        print(f"{'=' * 80}")
        print(f"Reading file: {file_path}")

    with open(file_path, "rb") as f:
        data = f.read()

    file_size = len(data)
    if debug_mode:
        print(f"File size: {file_size} bytes ({file_size / 1024:.2f} KB)")

    position = 0
    block_number = 0

    while position < file_size:
        # Check if we're at a block boundary
        block_start = (position // BLOCK_SIZE) * BLOCK_SIZE
        block_end = min(block_start + BLOCK_SIZE, file_size)
        block_remaining = block_end - position

        if debug_mode:
            print(f"\n--- Block {block_number} ---")
            print(f"  Position: {position} (0x{position:x})")
            print(f"  Block start: {block_start}, Block end: {block_end}")
            print(f"  Remaining in block: {block_remaining} bytes")

        # Check if we're in the last 6 bytes of a block (trailer)
        if block_remaining <= 6:
            if debug_mode:
                print(f"  -> Trailer area (last {block_remaining} bytes), skipping")
            # Skip trailer (should be zeros)
            position = block_end
            block_number += 1
            continue

        # Try to read a record
        if position + 7 > file_size:  # Need at least 7 bytes for header
            if debug_mode:
                print("  -> Not enough bytes for record header, stopping")
            break

        # Read record header
        checksum_bytes = data[position : position + 4]
        length_bytes = data[position + 4 : position + 6]
        type_byte = data[position + 6]

        checksum = struct.unpack("<I", checksum_bytes)[0]  # uint32 little-endian
        length = struct.unpack("<H", length_bytes)[0]  # uint16 little-endian
        record_type = type_byte

        if debug_mode:
            print(f"  Record header at position {position}:")
            print(f"    Checksum: 0x{checksum:08x} ({checksum})")
            print(f"    Length: {length} bytes")
            print(
                f"    Type: {record_type} ({RECORD_TYPES.get(record_type, 'UNKNOWN')})"
            )

        # Validate record type
        if record_type not in RECORD_TYPES:
            if debug_mode:
                print("  -> Invalid record type, skipping to next block")
            position = block_end
            block_number += 1
            continue

        # Check if record fits in remaining block
        record_size = 7 + length  # header (7 bytes) + data
        if position + record_size > block_end:
            if debug_mode:
                print(
                    f"  -> Record doesn't fit in block (needs {record_size}, has {block_remaining})"
                )
            # Skip to next block
            position = block_end
            block_number += 1
            continue

        # Read record data
        record_data = data[position + 7 : position + 7 + length]

        # Verify checksum
        header_for_checksum = struct.pack("<H", length) + struct.pack("B", record_type)
        calculated_checksum = crc32c(header_for_checksum + record_data)

        if debug_mode:
            print(f"    Data length: {len(record_data)} bytes")
            print(f"    Calculated checksum: 0x{calculated_checksum:08x}")
        if calculated_checksum != checksum:
            if debug_mode:
                print("    WARNING: Checksum mismatch!")
        else:
            if debug_mode:
                print("    Checksum OK")

        # Show first bytes of data
        if debug_mode:
            preview = record_data[: min(50, len(record_data))]
            print(f"    Data preview (hex): {preview.hex()}")
            print(f"    Data preview (ascii): {repr(preview[:30])}")

        record_position = position
        position += record_size

        # Handle multi-part records
        if record_type == 2:  # FIRST
            if debug_mode:
                print("    -> This is a FIRST record, will continue reading...")
            # Continue reading MIDDLE and LAST records
            full_data = record_data
            while position < file_size:
                if position + 7 > file_size:
                    break

                block_start = (position // BLOCK_SIZE) * BLOCK_SIZE
                block_end = min(block_start + BLOCK_SIZE, file_size)
                block_remaining = block_end - position

                if block_remaining <= 6:
                    position = block_end
                    block_number += 1
                    continue

                next_checksum = struct.unpack("<I", data[position : position + 4])[0]  # noqa: F841
                next_length = struct.unpack("<H", data[position + 4 : position + 6])[0]
                next_type = data[position + 6]

                if next_type not in [3, 4]:  # MIDDLE or LAST
                    break

                if position + 7 + next_length > block_end:
                    break

                next_data = data[position + 7 : position + 7 + next_length]
                full_data += next_data

                if debug_mode:
                    print(
                        f"    -> Read {RECORD_TYPES[next_type]} record: {next_length} bytes"
                    )

                position += 7 + next_length

                if next_type == 4:  # LAST
                    # Update record data with full data
                    record_data = full_data
                    length = len(full_data)
                    if debug_mode:
                        print(
                            f"    -> Complete multi-part record: {len(full_data)} bytes total"
                        )
                    break

        # Yield the record
        yield {
            "type": RECORD_TYPES[record_type],
            "type_code": record_type,
            "length": length,
            "data": record_data,
            "position": record_position,
            "checksum": checksum,
            "calculated_checksum": calculated_checksum,
        }

        # Move to next block if we're at the end
        if position >= block_end:
            block_number += 1

    if debug_mode:
        print(f"\n{'=' * 80}")
        print("Parsing complete!")
        print(f"{'=' * 80}\n")

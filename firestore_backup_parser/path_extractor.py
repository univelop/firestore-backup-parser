#!/usr/bin/env python3
"""
Lightweight path extraction from Firestore backup records.

This module provides efficient path extraction without fully parsing
the entire protobuf record, which is much faster for filtering records.
"""

from typing import Optional

try:
    # Try absolute imports (when installed as package)
    from firestore_backup_parser.generated import firestore_export_pb2
except ImportError:
    # Fall back to relative imports (when run as script)
    from generated import firestore_export_pb2


def extract_path(record_data: bytes) -> Optional[str]:
    """Extract the full document path from a Firestore backup record.

    This function uses PathOnlyRecord which only contains the doc_key field,
    making it much faster than parsing the full ExportRecord with all fields.

    Args:
        record_data: Raw bytes from a LevelDB record containing an ExportRecord

    Returns:
        The full document path as a string (e.g., "collection1/doc1/subcollection1/doc2")
        Returns None if no path is found or if parsing fails.
    """
    try:
        # Parse using minimal PathOnlyRecord message (only doc_key field, much faster)
        path_record = firestore_export_pb2.PathOnlyRecord()  # type: ignore
        path_record.ParseFromString(record_data)

        # Check if doc_key exists
        if not path_record.HasField("doc_key"):
            return None

        doc_key = path_record.doc_key

        # Check if path exists
        if not doc_key.HasField("path"):
            return None

        path = doc_key.path

        # Build path segments
        path_segments = []
        for segment in path.segment:
            if segment.HasField("collection_id"):
                path_segments.append(segment.collection_id)
            if segment.HasField("document_id"):
                path_segments.append(segment.document_id)

        if not path_segments:
            return None

        return "/".join(path_segments)

    except Exception:
        # If parsing fails for any reason, return None
        return None


def path_matches_prefix(record_data: bytes, prefix: str) -> bool:
    """Check if a record's path matches the given prefix.

    This is more efficient than extracting the full path and comparing,
    as it can short-circuit early. However, for simplicity, it currently
    extracts the full path and checks if it starts with the prefix.

    Args:
        record_data: Raw bytes from a LevelDB record containing an ExportRecord
        prefix: The path prefix to match (e.g., "collection1" or "collection1/doc1")

    Returns:
        True if the record's path starts with the given prefix, False otherwise.
    """
    path = extract_path(record_data)

    if path is None:
        return False

    # Normalize prefix (remove leading/trailing slashes for comparison)
    normalized_prefix = prefix.strip("/")
    normalized_path = path.strip("/")

    # Check if path starts with prefix
    if not normalized_prefix:
        return True  # Empty prefix matches all

    # Split into segments for more accurate matching
    prefix_segments = normalized_prefix.split("/")
    path_segments = normalized_path.split("/")

    if len(path_segments) < len(prefix_segments):
        return False

    # Check if all prefix segments match
    for i, prefix_seg in enumerate(prefix_segments):
        if i >= len(path_segments) or path_segments[i] != prefix_seg:
            return False

    return True

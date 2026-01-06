#!/usr/bin/env python3
# type: ignore
"""
Generic flattening logic for Firestore backup records.
Converts protobuf messages to flat JSON structures.
"""

from datetime import datetime, timezone
from google.protobuf import json_format
from generated import firestore_export_pb2
from typing import Optional


def parse_timestamp_from_int(timestamp_int) -> datetime:
    """Parse timestamp from integer value.

    Firestore timestamps can be stored as nanoseconds since epoch.

    Args:
        timestamp_int: Integer timestamp (likely nanoseconds since epoch)
                      Can be int, str, or other numeric type

    Returns:
        datetime object
    """
    # Convert to int if it's a string or other type
    if isinstance(timestamp_int, str):
        try:
            timestamp_int = int(timestamp_int)
        except ValueError:
            raise ValueError(
                f"Unable to convert timestamp string to int: {timestamp_int}"
            )
    elif not isinstance(timestamp_int, (int, float)):
        try:
            timestamp_int = int(timestamp_int)
        except (ValueError, TypeError):
            raise ValueError(
                f"Unable to convert timestamp to int: {timestamp_int} (type: {type(timestamp_int)})"
            )

    # Try nanoseconds first (common in Firestore)
    # Always parse as UTC to avoid timezone conversion issues
    try:
        dt = datetime.fromtimestamp(timestamp_int / 1e6, tz=timezone.utc)
        return dt
    except (ValueError, OSError):
        raise ValueError(f"Unable to parse timestamp from int: {timestamp_int}")


def decode_bytes_from_json(bytes_value):
    """Decode bytes from JSON representation (base64 or hex string).

    json_format.MessageToDict converts bytes to base64 strings.
    """
    import base64

    if isinstance(bytes_value, str):
        # Try base64 first (protobuf JSON format uses base64)
        try:
            return base64.b64decode(bytes_value)
        except Exception:
            # Try hex as fallback
            try:
                return bytes.fromhex(bytes_value)
            except Exception:
                # Try as UTF-8 string
                return bytes_value.encode("utf-8")
    elif isinstance(bytes_value, bytes):
        return bytes_value
    else:
        raise ValueError(f"Unexpected bytes value type: {type(bytes_value)}")


def flatten_value(value_obj, kind: Optional[int] = None):
    """Flatten a Value protobuf object based on its kind.

    Args:
        value_obj: The Value protobuf message
        kind: The kind field from FieldEntry (7 = timestamp, 19 = nested protobuf)

    Returns:
        Flattened value (string, number, bool, dict, etc.)

    Raises:
        ValueError: If kind is set to an unsupported value (not 7, 19, or None)
    """
    # Check if kind is provided
    if kind == 7:
        # Timestamp - convert to full ISO string
        # Timestamps are stored as int_value
        if value_obj.int_value is not None:
            try:
                dt = parse_timestamp_from_int(value_obj.int_value)
                # Return full ISO 8601 format with timezone (UTC)
                if dt.tzinfo is None:
                    # If no timezone info, assume UTC
                    from datetime import timezone

                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.isoformat()
            except Exception as e:
                raise ValueError(f"Failed to parse timestamp from int (kind=7): {e}")
        else:
            raise ValueError("Expected int_value for timestamp (kind=7)")

    elif kind == 19:
        # Nested protobuf - parse again
        if value_obj.bytes_or_string_or_embedded:
            # Try MapContainer first (for nested objects/maps with field 14 support)
            try:
                map_container = firestore_export_pb2.MapContainer()
                map_container.ParseFromString(value_obj.bytes_or_string_or_embedded)
                map_json = json_format.MessageToDict(map_container)
                # Flatten the entries in the map
                result = {}
                # Check both field 14 and field 15 entries
                entries = map_json.get("entry", []) + map_json.get("entry14", [])
                for entry in entries:
                    key = entry.get("key", "")
                    if key:
                        entry_kind = entry.get("kind")
                        entry_flags = entry.get("flags", 0)

                        # Flatten the value
                        if "value" in entry:
                            flattened_value = flatten_value_from_dict(
                                entry["value"], entry_kind
                            )
                        elif entry_kind == 24:
                            # Empty array
                            flattened_value = []
                        else:
                            continue

                        # If flags=1, wrap in array (indicates array type)
                        if entry_flags == 1:
                            flattened_value = [flattened_value]

                        # Check for duplicate keys - error if no flags=1
                        if key in result:
                            if entry_flags != 1:
                                raise ValueError(
                                    f"Duplicate key '{key}' in MapContainer without flags=1. "
                                    f"Keys must be unique unless flags=1 is set to indicate an array."
                                )
                            # If flags=1, extend the existing array
                            if not isinstance(result[key], list):
                                raise ValueError(
                                    f"Key '{key}' in MapContainer already exists as non-array value, "
                                    f"but duplicate entry has flags=1. Inconsistent state."
                                )
                            # Extend the array with the new value(s)
                            if isinstance(flattened_value, list):
                                result[key].extend(flattened_value)
                            else:
                                result[key].append(flattened_value)
                        else:
                            result[key] = flattened_value
                return result
            except Exception as e:
                raise ValueError(f"Failed to parse nested protobuf (kind=19): {e}")
        else:
            raise ValueError(
                "Expected bytes_or_string_or_embedded for nested protobuf (kind=19)"
            )

    elif kind == 24:
        # Array type - when value is empty, it's an empty array
        # Check if value is empty (no fields set)
        if not any(
            [
                value_obj.HasField("int_value"),
                value_obj.HasField("bool_value"),
                value_obj.HasField("bytes_or_string_or_embedded"),
                value_obj.HasField("double_value"),
                value_obj.HasField("map_container"),
            ]
        ):
            return []
        # TODO: Handle non-empty arrays if needed
        # For now, if there's a value, we might need to parse it differently
        # But based on user's description, empty arrays are the main concern
        return []

    elif kind is not None:
        # Unknown kind - throw error as requested
        raise ValueError(
            f"Unsupported kind value: {kind}. Only kind=7 (timestamp), kind=19 (nested protobuf), and kind=24 (array) are currently supported."
        )

    # Handle other value types (when kind is None, infer from value)
    if value_obj.HasField("int_value"):
        return value_obj.int_value

    if value_obj.HasField("bool_value"):
        return value_obj.bool_value

    if value_obj.HasField("double_value"):
        return value_obj.double_value

    if value_obj.HasField("bytes_or_string_or_embedded"):
        # Try to decode as UTF-8 string
        try:
            return value_obj.bytes_or_string_or_embedded.decode("utf-8")
        except UnicodeDecodeError:
            # If not valid UTF-8, return as base64 or hex
            return value_obj.bytes_or_string_or_embedded.hex()

    if value_obj.HasField("map_container"):
        # Handle map container
        map_json = json_format.MessageToDict(value_obj.map_container)
        result = {}
        if "entry" in map_json:
            for entry in map_json["entry"]:
                key = entry.get("key", "")
                if key and "value" in entry:
                    entry_kind = entry.get("kind")
                    result[key] = flatten_value_from_dict(entry["value"], entry_kind)
        return result

    return None


def flatten_value_from_dict(value_dict: dict, kind: int = None):
    """Flatten a value from a JSON dict (converted from protobuf).

    This is a helper for when we already have JSON representation.

    Raises:
        ValueError: If kind is set to an unsupported value (not 7, 19, or None)
    """
    if kind == 7:
        # Timestamp
        # Timestamps are stored as intValue
        if "intValue" in value_dict:
            try:
                dt = parse_timestamp_from_int(value_dict["intValue"])
                # Return full ISO 8601 format with timezone (UTC)
                if dt.tzinfo is None:
                    # If no timezone info, assume UTC
                    from datetime import timezone

                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.isoformat()
            except Exception as e:
                raise ValueError(f"Failed to parse timestamp from int (kind=7): {e}")
        else:
            raise ValueError("Expected intValue for timestamp (kind=7)")

    elif kind == 19:
        # Nested protobuf
        if "bytesOrStringOrEmbedded" in value_dict:
            data = decode_bytes_from_json(value_dict["bytesOrStringOrEmbedded"])
            # Try MapContainer first (for nested objects/maps with field 14 support)
            try:
                map_container = firestore_export_pb2.MapContainer()
                map_container.ParseFromString(data)
                map_json = json_format.MessageToDict(map_container)
                result = {}
                # Check both field 14 and field 15 entries
                entries = map_json.get("entry", []) + map_json.get("entry14", [])
                for entry in entries:
                    key = entry.get("key", "")
                    if key:
                        entry_kind = entry.get("kind")
                        entry_flags = entry.get("flags", 0)

                        # Flatten the value
                        if "value" in entry:
                            flattened_value = flatten_value_from_dict(
                                entry["value"], entry_kind
                            )
                        elif entry_kind == 24:
                            # Empty array
                            flattened_value = []
                        else:
                            continue

                        # If flags=1, wrap in array (indicates array type)
                        if entry_flags == 1:
                            flattened_value = [flattened_value]

                        # Check for duplicate keys - error if no flags=1
                        if key in result:
                            if entry_flags != 1:
                                raise ValueError(
                                    f"Duplicate key '{key}' in MapContainer without flags=1. "
                                    f"Keys must be unique unless flags=1 is set to indicate an array."
                                )
                            # If flags=1, extend the existing array
                            if not isinstance(result[key], list):
                                raise ValueError(
                                    f"Key '{key}' in MapContainer already exists as non-array value, "
                                    f"but duplicate entry has flags=1. Inconsistent state."
                                )
                            # Extend the array with the new value(s)
                            if isinstance(flattened_value, list):
                                result[key].extend(flattened_value)
                            else:
                                result[key].append(flattened_value)
                        else:
                            result[key] = flattened_value
                return result
            except Exception:
                # If that fails, try ExportRecord (nested document)
                try:
                    nested_record = firestore_export_pb2.ExportRecord()
                    nested_record.ParseFromString(data)
                    nested_json = json_format.MessageToDict(nested_record)
                    return flatten_fields(nested_json.get("fields", []))
                except Exception as e:
                    raise ValueError(f"Failed to parse nested protobuf (kind=19): {e}")
        raise ValueError(
            "Expected bytesOrStringOrEmbedded for nested protobuf (kind=19)"
        )

    elif kind == 24:
        # Array type - when value is empty, it's an empty array
        # Check if value_dict is empty (no value fields present)
        if not any(
            [
                "intValue" in value_dict,
                "boolValue" in value_dict,
                "bytesOrStringOrEmbedded" in value_dict,
                "doubleValue" in value_dict,
                "mapContainer" in value_dict,
            ]
        ):
            return []
        # TODO: Handle non-empty arrays if needed
        # For now, if there's a value, we might need to parse it differently
        # But based on user's description, empty arrays are the main concern
        return []

    elif kind is not None:
        # Unknown kind - throw error as requested
        raise ValueError(
            f"Unsupported kind value: {kind}. Only kind=7 (timestamp), kind=19 (nested protobuf), and kind=24 (array) are currently supported."
        )

    # Handle other types (when kind is None, infer from value)
    if "intValue" in value_dict:
        return value_dict["intValue"]

    if "boolValue" in value_dict:
        return value_dict["boolValue"]

    if "doubleValue" in value_dict:
        return value_dict["doubleValue"]

    if "bytesOrStringOrEmbedded" in value_dict:
        try:
            data = decode_bytes_from_json(value_dict["bytesOrStringOrEmbedded"])
            return data.decode("utf-8")
        except (UnicodeDecodeError, ValueError):
            # If not valid UTF-8, return the original value
            return value_dict["bytesOrStringOrEmbedded"]

    if "mapContainer" in value_dict:
        result = {}
        map_container = value_dict["mapContainer"]
        # Check both field 14 and field 15 entries
        entries = map_container.get("entry", []) + map_container.get("entry14", [])
        for entry in entries:
            key = entry.get("key", "")
            if key:
                entry_kind = entry.get("kind")
                # Handle empty values (for arrays with kind=24)
                if "value" in entry:
                    result[key] = flatten_value_from_dict(entry["value"], entry_kind)
                elif entry_kind == 24:
                    # Empty array
                    result[key] = []
        return result

    return None


def flatten_fields(fields):
    """Flatten a list of FieldEntry objects into a flat dictionary.

    Args:
        fields: List of FieldEntry protobuf messages or JSON dicts

    Returns:
        Flat dictionary with field keys as top-level keys.
        When flags=1, the value is wrapped in an array, and duplicate keys with flags=1 extend the array.

    Raises:
        ValueError: If a duplicate key is found without flags=1 set.
    """
    result = {}

    for field in fields:
        # Handle both protobuf objects and JSON dicts
        if hasattr(field, "key"):  # Protobuf object
            key = field.key
            kind = field.kind if field.HasField("kind") else None
            flags = field.flags if field.HasField("flags") else 0
            value_obj = field.value

            if key:
                try:
                    flattened_value = flatten_value(value_obj, kind)
                    # If flags=1, wrap in array (indicates array type)
                    if flags == 1:
                        flattened_value = [flattened_value]

                    # Check for duplicate keys - error if no flags=1
                    if key in result:
                        if flags != 1:
                            raise ValueError(
                                f"Duplicate key '{key}' found without flags=1. "
                                f"Keys must be unique unless flags=1 is set to indicate an array."
                            )
                        # If flags=1, extend the existing array
                        if not isinstance(result[key], list):
                            raise ValueError(
                                f"Key '{key}' already exists as non-array value, "
                                f"but duplicate entry has flags=1. Inconsistent state."
                            )
                        # Extend the array with the new value(s)
                        if isinstance(flattened_value, list):
                            result[key].extend(flattened_value)
                        else:
                            result[key].append(flattened_value)
                    else:
                        result[key] = flattened_value
                except ValueError as e:
                    if kind is not None:
                        raise ValueError(
                            f"Error processing field '{key}' (kind={kind}): {e}"
                        )
                    else:
                        raise ValueError(f"Error processing field '{key}': {e}")

        else:  # JSON dict
            key = field.get("key", "")
            kind = field.get("kind")
            flags = field.get("flags", 0)
            value = field.get("value", {})

            if key:
                try:
                    flattened_value = flatten_value_from_dict(value, kind)
                    # If flags=1, wrap in array (indicates array type)
                    if flags == 1:
                        flattened_value = [flattened_value]

                    # Check for duplicate keys - error if no flags=1
                    if key in result:
                        if flags != 1:
                            raise ValueError(
                                f"Duplicate key '{key}' found without flags=1. "
                                f"Keys must be unique unless flags=1 is set to indicate an array."
                            )
                        # If flags=1, extend the existing array
                        if not isinstance(result[key], list):
                            raise ValueError(
                                f"Key '{key}' already exists as non-array value, "
                                f"but duplicate entry has flags=1. Inconsistent state."
                            )
                        # Extend the array with the new value(s)
                        if isinstance(flattened_value, list):
                            result[key].extend(flattened_value)
                        else:
                            result[key].append(flattened_value)
                    else:
                        result[key] = flattened_value
                except ValueError as e:
                    if kind is not None:
                        raise ValueError(
                            f"Error processing field '{key}' (kind={kind}): {e}"
                        )
                    else:
                        raise ValueError(f"Error processing field '{key}': {e}")
            elif not key and "value" in field:
                # Handle case where key might be missing but value exists
                # This shouldn't happen normally, but handle gracefully
                pass

    return result


def process_record(record_data: bytes):
    """Process a single record from LevelDB.

    Args:
        record_data: Raw bytes from LevelDB record

    Returns:
        Tuple of (protobuf_json, flattened_json)
    """
    # Parse as protobuf
    export_record = firestore_export_pb2.ExportRecord()
    export_record.ParseFromString(record_data)

    # Convert to JSON using protobuf's built-in method
    protobuf_json = json_format.MessageToDict(export_record)

    # Flatten the fields
    fields = export_record.fields
    flattened = flatten_fields(fields)

    # Also include document key info if available
    if export_record.doc_key:
        if export_record.doc_key.path:
            path_segments = []
            for segment in export_record.doc_key.path.segment:
                if segment.collection_id:
                    path_segments.append(segment.collection_id)
                if segment.document_id:
                    path_segments.append(segment.document_id)
            if path_segments:
                flattened["_path"] = "/".join(path_segments)
        if export_record.doc_key.database_id:
            flattened["_databaseId"] = export_record.doc_key.database_id

    return protobuf_json, flattened

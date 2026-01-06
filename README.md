# Firestore Backup Parser

A Python CLI tool to parse and flatten Firestore backup records from LevelDB log files. This tool extracts Firestore documents from backup files and converts them into flattened JSON format, organized by collection kind.

## ⚠️ Important Disclaimer

**This project is a crude reverse engineering effort** to parse Firestore backup files. The Firestore backup format is **intellectual property of Google** and is directly connected to Google's proprietary systems. This tool is provided as-is for educational and research purposes.

**Current Limitations:**

- Only **basic data types** are currently supported (strings, numbers, booleans, timestamps, nested objects, arrays)
- Advanced Firestore data types such as **GeoPoint data will most likely not work** correctly
- The parsing logic is based on reverse engineering and may not handle all edge cases
- Use at your own risk - always verify the output data for accuracy

## Features

- Parses LevelDB log format files from Firestore backups
- Extracts and filters records by document path prefix
- Flattens nested Firestore document structures to JSON
- Groups output by collection kind (one JSONL file per kind)
- Handles basic data types: strings, numbers, booleans, timestamps, nested objects, and arrays
- Progress tracking with progress bars

## Installation

### From Source

1. Clone the repository:

```bash
git clone https://github.com/yourusername/firestore-backup-parser.git
cd firestore-backup-parser
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Install as a package (optional, for CLI command):

```bash
pip install -e .
```

## Usage

### Basic Usage

Parse a Firestore backup folder and filter by path prefix:

```bash
firestore-backup-parser /path/to/backup/folder collection1
```

This will:

- Find all LevelDB log files in the backup folder
- Filter records matching the path prefix `collection1`
- Create JSONL files in `backup_folder/output/` (one file per collection kind)

### Advanced Usage

Specify a custom output directory:

```bash
firestore-backup-parser /path/to/backup/folder collection1 -o /path/to/output
```

Filter by a more specific path:

```bash
firestore-backup-parser /path/to/backup/folder "collection1/doc1/subcollection1" -o ./output
```

### Command-Line Options

```
positional arguments:
  backup_folder         Path to the Firestore backup folder
  path_prefix           Path prefix to filter records (e.g., 'collection1' or 'collection1/doc1')

optional arguments:
  -o, --output OUTPUT   Output directory for JSONL files (default: backup_folder/output)
  -h, --help            Show help message and exit
```

## Output Format

The tool creates one JSONL file per collection kind found in the filtered records. Each line in the JSONL file is a flattened JSON object representing a Firestore document.

### Example Output

For a document with path `collection1/doc1`, the flattened JSON might look like:

```json
{
  "_path": "collection1/doc1",
  "_databaseId": "e~my-database",
  "field1": "value1",
  "field2": 123,
  "nested_field": {
    "subfield": "value"
  },
  "timestamp_field": "2023-01-01T00:00:00+00:00"
}
```

## Project Structure

```
firestore_backup_parser/
├── firestore_backup_parser/  # Main package
│   ├── __init__.py              # Package initialization
│   ├── parse_backup.py          # Main CLI entry point
│   ├── leveldb_parser.py        # LevelDB log format parser
│   ├── path_extractor.py        # Efficient path extraction
│   ├── flatten_logic.py         # Protobuf to JSON flattening logic
│   ├── firestore_export.proto   # Protobuf schema definition
│   └── generated/               # Generated protobuf code
│       ├── __init__.py
│       └── firestore_export_pb2.py
├── examples/                # Example scripts
│   └── example_parse_and_flatten.py
├── requirements.txt         # Python dependencies
├── pyproject.toml           # Package configuration
├── LICENSE                  # License file
└── README.md                # This file
```

## Requirements

- Python 3.8 or higher
- protobuf >= 4.21.0
- tqdm >= 4.65.0

## Development

### Setting Up Development Environment

```bash
# Clone the repository
git clone https://github.com/yourusername/firestore-backup-parser.git
cd firestore-backup-parser

# Create a virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install in development mode
pip install -e .
```

### Regenerating Protobuf Code

If you modify `firestore_export.proto`, regenerate the Python code:

```bash
protoc --python_out=firestore_backup_parser/generated firestore_backup_parser/firestore_export.proto
```

## License

MIT License - see LICENSE file for details

Copyright (c) 2024 Univelop GmbH

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

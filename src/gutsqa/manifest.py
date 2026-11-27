import re
from pathlib import Path

def table_id(name):
    stem = Path(name).stem.lower()
    return stem if re.fullmatch(r'[a-z][a-z0-9_-]*-table[0-9]+', stem) else None

def normalize_structure(value):
    return 'BackgroundColor' if str(value).lower() == 'backgroundcolor' else value

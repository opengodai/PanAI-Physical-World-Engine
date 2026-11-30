"""Resolve only declared species IDs, Chinese names and native crop preset names."""
import json
from pathlib import Path

SPECIES = json.loads(Path(__file__).with_name("physical_ai_species.json").read_bytes())


def resolve_species(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a species ID or catalog name")
    name = value.strip().casefold()
    for item in SPECIES:
        if name in {item.get(key, "").casefold() for key in ("id", "name", "preset")}:
            return item
    raise ValueError("Species is not in the PanAI catalog")

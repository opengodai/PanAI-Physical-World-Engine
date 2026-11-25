import ctypes
import hashlib
import json
import math
import os

FILL_SOLVER_TIMEOUT = 720
FILL_CUDA_SOLVER_TIMEOUT = 1500
FILL_PREPARATION_TIMEOUT = 300


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def publish(source, destination):
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), destination)


def work_order(data):
    if not isinstance(data, dict) or set(data) != {"part", "revision", "lot"} or not all(
        isinstance(v, str) and v.strip() for v in data.values()
    ):
        raise ValueError("A work order requires nonempty part, revision and lot strings")
    return data


def cuda_devices(value):
    """Return the explicit ordinals for a single-host casting work order."""
    if isinstance(value, str):
        parts = value.split(",")
        if any(not s.isascii() or not s.isdecimal() for s in parts):
            raise ValueError("Expected comma-separated CUDA ordinals")
        value = [int(s) for s in parts]
    if (not isinstance(value, list) or not value
            or any(type(i) is not int or not 0 <= i <= 2147483647 for i in value)
            or len(set(value)) != len(value)):
        raise ValueError("Expected a nonempty list of distinct nonnegative CUDA ordinals")
    return value


def validate_cuda_partitions(cards, devices, total, counter, *, steps=None):
    """Require a disjoint cover of the mesh and completed work on each physical device."""
    if not isinstance(cards, list) or len(cards) != len(devices) or type(total) is not int or total < 1:
        raise ValueError("Invalid CUDA partition count or mesh size")
    physical = set()
    first = 0
    for card, ordinal in zip(cards, devices, strict=True):
        rows, pci = card["rows"], card["pciBus"]
        work, elapsed = card[counter], card["kernelMs"]
        if (card["device"] != ordinal or card["firstRow"] != first or type(rows) is not int or rows <= 0
                or not isinstance(pci, str) or not pci or pci in physical or type(work) is not int or work <= 0
                or (steps is not None and work != steps) or type(elapsed) not in (int, float)
                or not math.isfinite(elapsed) or elapsed <= 0):
            raise ValueError("Missing physical GPU work or invalid matrix row ownership")
        first += rows
        physical.add(pci)
    if first != total:
        raise ValueError("CUDA partitions do not cover the complete field")

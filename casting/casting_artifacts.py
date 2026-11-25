import ctypes
import hashlib
import json
import os

FILL_SOLVER_TIMEOUT = 720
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

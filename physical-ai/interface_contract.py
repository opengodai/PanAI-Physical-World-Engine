"""Portable interface contracts for native coupled simulations."""

import hashlib
import json
import math


def exchange(source, target, quantity, unit, reference_frame, sample_support):
    return {"source": source, "target": target, "quantity": quantity, "unit": unit, "shape": "vector3",
            "referenceFrame": reference_frame, "sampleSupport": sample_support, "timeKind": "window-end"}


def contract(method, step_seconds, exchanges, checks, rollback):
    if not math.isfinite(step_seconds) or step_seconds <= 0:
        raise ValueError("Invalid physical interface time window")
    return {"schema": "panai.physical-interface.v1", "method": method, "timeWindowSeconds": step_seconds,
            "exchanges": exchanges, "acceptance": checks, "rollback": rollback}


def publish(path, expected, declared=None):
    if declared is not None and declared != expected:
        raise ValueError("Requested coupling interface does not match the native units, time window or rollback capability")
    contents = json.dumps(expected, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"
    path.write_bytes(contents)
    return hashlib.sha256(contents).hexdigest()

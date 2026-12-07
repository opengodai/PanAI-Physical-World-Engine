"""Bounded SI-unit batch bridge for the auxiliary building-heat exchange."""
import ctypes
import math
import os
from pathlib import Path


class Segment(ctypes.Structure):
    _fields_ = [("duration_s", ctypes.c_double), ("initial_w", ctypes.c_double),
                ("slope_w_per_s", ctypes.c_double), ("decay_per_s", ctypes.c_double),
                ("available_w", ctypes.c_double)]


def native_integrals(windows, caps, *, mode="auto", workers=None):
    """Return per-window delivered joules, or None for source-only Python mode."""
    if mode not in ("auto", "python", "cpu", "cuda"):
        raise ValueError("Unknown thermal exchange execution mode")
    if mode == "python":
        return None
    library = Path(__file__).with_name("libpanai-thermal-exchange.so")
    if not library.is_file():
        if mode == "auto":
            return None
        raise RuntimeError("Native thermal exchange library unavailable")
    if len(windows) != len(caps):
        raise ValueError("Thermal windows and caps must share a clock")
    if workers is None:
        workers = min(4, os.cpu_count() or 1)
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError("Thermal native worker count must be 1–8")
    pieces = [(p.duration, p.initial, p.slope, p.decay, cap)
              for window, cap in zip(windows, caps, strict=True) for p in window]
    if len(pieces) > 1 << 20:
        raise ValueError("Thermal exchange batch exceeds native limit")
    if not pieces:
        return [0.] * len(windows)
    native = ctypes.CDLL(str(library))
    symbol = "panai_thermal_exchange_cuda" if mode == "cuda" else "panai_thermal_exchange_cpu"
    try:
        fn = getattr(native, symbol)
    except AttributeError as error:
        raise RuntimeError(f"Native thermal exchange mode unavailable: {mode}") from error
    fn.argtypes = [ctypes.POINTER(Segment), ctypes.c_size_t,
                   ctypes.POINTER(ctypes.c_double), ctypes.c_uint]
    fn.restype = ctypes.c_int
    data = (Segment * len(pieces))(*(Segment(*row) for row in pieces))
    delivered = (ctypes.c_double * len(pieces))()
    status = fn(data, len(pieces), delivered, workers)
    if status:
        raise RuntimeError(f"Native thermal exchange rejected batch, status {status}")
    result, cursor = [], 0
    for window in windows:
        end = cursor + len(window)
        result.append(math.fsum(delivered[cursor:end]))
        cursor = end
    return result

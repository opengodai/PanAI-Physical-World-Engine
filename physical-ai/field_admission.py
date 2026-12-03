"""Give native-reference comparisons a shared field admission contract."""


class ProxyRejected(ValueError):
    def __init__(self, reason, message, metrics=None):
        super().__init__(message)
        self.reason = reason
        self.metrics = metrics or {}


def compare(candidate, reference, lower, upper, scale, rmse_limit):
    import numpy as np

    if (candidate.shape != reference.shape or not np.all(np.isfinite(candidate))
            or np.min(candidate) < lower or np.max(candidate) > upper):
        raise ProxyRejected("physical-bounds", "The surrogate field violates its declared physical bounds")
    delta = (candidate - reference) * scale
    rmse = float(np.sqrt(np.mean(delta * delta)))
    metrics = {"rmse": rmse, "maximumAbsoluteError": float(np.max(np.abs(delta)))}
    if rmse > rmse_limit:
        raise ProxyRejected("rmse-limit", f"Held-out native field RMSE {rmse:g} exceeds {rmse_limit:g}", metrics)
    return metrics

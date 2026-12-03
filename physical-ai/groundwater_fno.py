"""PhysicsNeMo surrogate for a bounded, independently solved groundwater case."""

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import runpy


SCHEMA = "panai.groundwater-head-reference.v1"
MODEL_SCHEMA = "panai.groundwater-fno-model.v1"
MODEL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
SHA256 = re.compile(r"[0-9a-f]{64}")


def case_inputs(reference):
    import numpy as np

    grid = reference["grid"]
    rows, cols = (grid[key] for key in ("rows", "columns"))
    if any(type(n) is not int or not 8 <= n <= 24 for n in (rows, cols)):
        raise ValueError("Use a single confined layer with 8 to 24 cells per axis")
    dx, dy = (grid[key] for key in ("dxM", "dyM"))
    west, east = (reference["fixedHeads"][key] for key in ("west", "east"))
    if (not all(type(v) in (int, float) and math.isfinite(v) for v in (dx, dy, west, east))
            or min(dx, dy) <= 0 or not 1e-5 <= west - east <= 1e4):
        raise ValueError("Invalid cell spacing or west/east head gradient")
    conductivity = np.asarray(reference["conductivityMS"], dtype="<f8")
    if (conductivity.shape != (2, rows, cols) or not np.all(np.isfinite(conductivity))
            or np.min(conductivity) < 1e-14 or np.max(conductivity) > .1):
        raise ValueError("Invalid single-layer conductivity field")
    geometry = {"shape": [rows, cols], "cellSizeM": [float(dx), float(dy)]}
    shape = json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode("ascii")
    # Compare normalized physics, independent of the asset ID or head offset.
    identity = hashlib.sha256(shape + conductivity.tobytes()).hexdigest()
    return geometry, identity, conductivity, west, east


def native_case(reference):
    import numpy as np

    if reference["schema"] != SCHEMA:
        raise ValueError("Expected a MODFLOW groundwater-head reference")
    geometry, identity, conductivity, west, east = case_inputs(reference)
    head = np.asarray(reference["headM"], dtype="<f8")
    if (head.shape != tuple(geometry["shape"]) or not np.all(np.isfinite(head))
            or not np.allclose(head[:, 0], west, atol=1e-6, rtol=0)
            or not np.allclose(head[:, -1], east, atol=1e-6, rtol=0)
            or np.min(head) < east - 1e-6 or np.max(head) > west + 1e-6):
        raise ValueError("Native field is inconsistent with the single-layer boundary condition")
    return geometry, identity, conductivity, (head - east) / (west - east), west, east


def model():
    from physicsnemo.models.fno import FNO

    return FNO(in_channels=2, out_channels=1, decoder_layer_size=16, dimension=2,
               latent_channels=12, num_fno_layers=2, num_fno_modes=4, padding=2)


def features(conductivity):
    import numpy as np
    import torch

    return torch.from_numpy(((np.log10(conductivity) + 5) / 2).astype(np.float32))


def normalized_prediction(network, inputs):
    import torch

    x = torch.linspace(0, 1, inputs.shape[-1], device=inputs.device, dtype=inputs.dtype)
    # A learned residual keeps the supplied Dirichlet edges exact.
    return 1 - x + 4 * x * (1 - x) * network(inputs)[:, 0]


def read_registration(model_id):
    registry = Path(os.environ["PANAI_PHYSICSNEMO_GROUNDWATER_REGISTRY"]).resolve(strict=True)
    if registry.stat().st_size > 131072:
        raise ValueError("Oversized groundwater model registry")
    registration = json.loads(registry.read_bytes())
    if registration["schema"] != MODEL_SCHEMA or registration["modelId"] != model_id:
        raise ValueError("Unknown groundwater model")
    return registry, registration


def admit_input(registration, geometry, identity, conductivity, rejected):
    if registration["geometry"] != geometry:
        raise rejected("model-domain", "The model was trained for a different MODFLOW grid")
    seen = registration["trainingCases"]
    if (not isinstance(seen, list) or not 2 <= len(seen) <= 1024
            or any(not isinstance(d, str) or not SHA256.fullmatch(d) for d in seen) or len(set(seen)) != len(seen)):
        raise ValueError("Invalid model training provenance")
    if identity in seen:
        raise ValueError("Validation reference was used to train the groundwater model")
    low, high = registration["trainingConductivityMS"]
    if float(conductivity.min()) < low or float(conductivity.max()) > high:
        raise rejected("model-domain", "Case conductivity lies outside the model training envelope")


def load_network(registry, registration):
    import torch

    filename = registration["weights"]
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.pt", filename):
        raise ValueError("Invalid checkpoint filename")
    path = registry.parent / filename
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Invalid groundwater checkpoint")
    with path.open("rb") as stream:
        contents = stream.read(16 * 1024 * 1024 + 1)
    digest = hashlib.sha256(contents).hexdigest()
    if len(contents) > 16 * 1024 * 1024 or digest != registration["weightsSha256"]:
        raise ValueError("Groundwater checkpoint SHA-256 mismatch")
    network = model()
    network.load_state_dict(torch.load(io.BytesIO(contents), map_location="cpu", weights_only=True))
    return network.eval(), digest


def trusted_model(model_id, geometry, identity, conductivity, rejected):
    registry, registration = read_registration(model_id)
    admit_input(registration, geometry, identity, conductivity, rejected)
    return load_network(registry, registration)


class PredictionRejected(ValueError):
    """A domain or physical-constraint rejection before native comparison."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def predict_head(network, registration, case):
    """Predict within a registered domain without accessing a native head field."""
    import numpy as np
    import torch

    geometry, identity, conductivity, west, east = case_inputs(case)
    admit_input(registration, geometry, identity, conductivity, PredictionRejected)
    with torch.inference_mode():
        estimate = normalized_prediction(network, features(conductivity)[None])[0].numpy()
    if (not np.all(np.isfinite(estimate)) or estimate.min() < -1e-6 or estimate.max() > 1.000001
            or not np.allclose(estimate[:, 0], 1., atol=1e-6, rtol=0)
            or not np.allclose(estimate[:, -1], 0., atol=1e-6, rtol=0)):
        raise PredictionRejected("physical-bounds", "Predicted head violates the bounded Dirichlet problem")
    head = east + estimate.astype(np.float64) * (west - east)
    head[:, 0], head[:, -1] = west, east
    return identity, head


def predict_offline(input_path, output_path):
    import torch

    case = json.loads(input_path.read_bytes())
    required = {"schemaVersion", "domainId", "modelId", "grid", "fixedHeads", "conductivityMS"}
    if (not isinstance(case, dict) or set(case) != required
            or type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1
            or any(not isinstance(case[key], str) or not MODEL_ID.fullmatch(case[key])
                   for key in ("domainId", "modelId"))):
        raise ValueError("Expected a schema v1 prediction-only groundwater input")
    registry, registration = read_registration(case["modelId"])
    torch.set_num_threads(1)
    network, digest = load_network(registry, registration)
    identity, field = predict_head(network, registration, case)
    result = {"schema": "panai.groundwater-provisional-head.v1", "modelId": case["modelId"],
              "domainId": case["domainId"], "caseSha256": identity, "modelSha256": digest,
              "grid": case["grid"], "unit": "m", "verification": "domain-and-boundaries",
              "headM": field.tolist()}
    with output_path.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False, separators=(",", ":"))
        stream.write("\n")


def run_job(_backend, _device, request):
    import torch

    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    admission = runpy.run_path(str(Path(__file__).with_name("physical_ai_field_admission.py")))
    job = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](job, ("schemaVersion", "domainId", "modelId", "maximumRmseM", "reference"), ("fallback",))
    if (type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1
            or not all(isinstance(job[key], str) and MODEL_ID.fullmatch(job[key]) for key in ("domainId", "modelId"))
            or job["reference"]["domainId"] != job["domainId"]):
        raise ValueError("Expected schema version 1 and the bound groundwater domain")
    limit = world["scalar"](job["maximumRmseM"], 1e-6, 100.)
    fallback = job.get("fallback", "reject")
    if fallback not in ("reject", "native"):
        raise ValueError("Choose reject or native for a rejected surrogate")
    reference = job["reference"]
    geometry, identity, conductivity, native, west, east = native_case(reference)
    head_range = west - east
    rejected = admission["ProxyRejected"]
    digest = None
    try:
        network, digest = trusted_model(job["modelId"], geometry, identity, conductivity, rejected)
        torch.set_num_threads(1)
        with torch.inference_mode():
            estimate = normalized_prediction(network, features(conductivity)[None])[0].numpy()
        compared = admission["compare"](estimate, native, -1e-6, 1.000001, head_range, limit)
    except rejected as error:
        if fallback == "reject":
            raise
        selected = {"schema": "panai.groundwater-head-selection.v1", "domainId": job["domainId"],
                    "modelId": job["modelId"], "modelSha256": digest, "referenceCaseSha256": identity,
                    "referenceSolverVersion": reference["solverVersion"], "grid": reference["grid"], "unit": "m",
                    "source": "native", "reason": error.reason, "maximumRmseM": limit,
                    "rmseM": error.metrics.get("rmse"),
                    "maximumAbsoluteErrorM": error.metrics.get("maximumAbsoluteError")}
        filename = "groundwater-head-selection.json"
        Path(filename).write_text(json.dumps({**selected, "headM": reference["headM"]},
                                            allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return {**selected, "files": [request.name, filename]}
    rmse, maximum = compared["rmse"], compared["maximumAbsoluteError"]
    metrics = {"schema": "panai.groundwater-head-prediction.v1", "domainId": job["domainId"],
               "modelId": job["modelId"], "modelSha256": digest, "referenceCaseSha256": identity,
               "referenceSolverVersion": reference["solverVersion"], "heldOut": True, "grid": reference["grid"],
               "unit": "m", "rmseM": rmse, "maximumAbsoluteErrorM": maximum}
    filename = "groundwater-head-prediction.json"
    Path(filename).write_text(json.dumps({**metrics, "predictedHeadM": (east + estimate * head_range).tolist()},
                                         allow_nan=False, separators=(",", ":")), encoding="utf-8")
    selection = "groundwater-head-selection.json"
    Path(selection).write_text(json.dumps({**metrics, "schema": "panai.groundwater-head-selection.v1", "source": "surrogate",
                                          "reason": "accepted", "maximumRmseM": limit,
                                          "headM": (east + estimate * head_range).tolist()},
                                         allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return {**metrics, "files": [request.name, filename, selection]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Offline provisional head prediction from a registered FNO")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    predict_offline(args.input, args.output)

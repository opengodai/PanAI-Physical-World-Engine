"""Apply a revisioned sample inspection policy to a completed garment simulation."""

import csv
import json
import math
from pathlib import Path
import re
import runpy


world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (world[key] for key in ("record", "scalar", "unique_object"))
PANEL_LIMITS = ("maximumTensileStrain", "maximumCompressiveStrain")
SEAM_LIMITS = ("maximumFinalSeamGapM", "maximumPeakSeamReactionN")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Garment inspection identifiers must be 1 to 64 ASCII ID characters")
    return value


def overrides(value, fields, maximum):
    if not isinstance(value, dict) or len(value) > maximum:
        raise ValueError("Invalid garment component limit overrides")
    result = {}
    for key, limits in value.items():
        record(limits, (), fields)
        if not limits:
            raise ValueError("A garment component override needs at least one limit")
        result[identifier(key)] = {name: scalar(number, 0, 1e10) for name, number in limits.items()}
    return result


def observed(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Garment inspection requires finite solver measurements")
    return float(value)


def checks_for(job, evidence):
    limits = {name: scalar(value, 0, 1e10) for name, value in
              record(job["limits"], PANEL_LIMITS + SEAM_LIMITS).items()}
    panels = overrides(job.get("panelLimits", {}), PANEL_LIMITS, 8)
    seams = overrides(job.get("seamLimits", {}), SEAM_LIMITS, 24)
    names = job.get("requiredSeams", [])
    if not isinstance(names, list) or len(names) > 24:
        raise ValueError("Expected a list of required garment seams")
    required = {identifier(name) for name in names}
    if len(required) != len(names):
        raise ValueError("Required garment seams must be unique")
    coverage = record(job.get("coverage", {}), (), ("minimumStopSeconds", "maximumSampleIntervalSeconds"))
    strain, sewing = evidence["strainPeaks"], evidence["seams"]
    if not isinstance(strain, dict) or not 1 <= len(strain) <= 8 or not isinstance(sewing, dict) or len(sewing) > 24:
        raise ValueError("Garment inspection evidence needs complete panel and seam data")
    checks = []

    def add(scope, target, metric, unit, comparator, limit, value, location=None):
        failed = value is None or (value > limit if comparator == "at-most" else value < limit)
        checks.append({"scope": scope, "target": target, "metric": metric, "unit": unit, "comparison": comparator,
                       "limit": limit, "observed": value, "status": "missing" if value is None else ("fail" if failed else "pass"),
                       "location": location})

    for key, row in sorted(strain.items()):
        identifier(key)
        for metric, source, sign in zip(PANEL_LIMITS, ("peakMaximumPrincipal", "peakMinimumPrincipal"), (1, -1), strict=True):
            peak = row[source]
            add("panel", key, metric, "1", "at-most", panels.get(key, {}).get(metric, limits[metric]),
                max(0., sign * observed(peak["value"])), peak)
    for key, row in sorted(sewing.items()):
        identifier(key)
        for metric, source, field, unit in zip(SEAM_LIMITS, ("finalGapM", "peakSampledReactionN"),
                                              ("finalGapLocation", "peakReactionLocation"), ("m", "N"), strict=True):
            add("seam", key, metric, unit, "at-most", seams.get(key, {}).get(metric, limits[metric]),
                scalar(row[source], 0, 1e10), {**row[field], "boundaries": row["boundaries"]})
    for key in sorted(panels.keys() - strain.keys()):
        add("panel", key, "present", "1", "at-least", 1, None)
    for key in sorted((seams.keys() | required) - sewing.keys()):
        add("seam", key, "present", "1", "at-least", 1, None)
    if "minimumStopSeconds" in coverage:
        add("run", job["garmentId"], "minimumStopSeconds", "s", "at-least",
            scalar(coverage["minimumStopSeconds"], 0, 100), evidence["stopSeconds"])
    if "maximumSampleIntervalSeconds" in coverage:
        add("run", job["garmentId"], "maximumSampleIntervalSeconds", "s", "at-most",
            scalar(coverage["maximumSampleIntervalSeconds"], .00001, 100), evidence["sampleIntervalSeconds"])
    return checks


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "garmentId", "policyId", "limits", "evidence"),
                 ("panelLimits", "seamLimits", "requiredSeams", "coverage"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected garment inspection schema version 1")
    garment, policy = identifier(job["garmentId"]), identifier(job["policyId"])
    keys = ("schema", "garmentId", "strainPeaks", "seams", "sampleCount", "stopSeconds", "sampleIntervalSeconds")
    data = record(job["evidence"], keys, ("design",))
    if (data["schema"] != "panai.garment-result.v1" or data["garmentId"] != garment or
            type(data["sampleCount"]) is not int or not 2 <= data["sampleCount"] <= 10001):
        raise ValueError("Inspection evidence must identify the same garment and a completed simulation")
    stop = scalar(data["stopSeconds"], .00001, 100)
    scalar(data["sampleIntervalSeconds"], .00001, stop)
    checks = checks_for(job, data)
    rejected = sum(row["status"] != "pass" for row in checks)
    report = {"schema": "panai.garment-inspection.v1", "garmentId": garment, "policyId": policy,
              "verdict": "fail" if rejected else "pass", "checkCount": len(checks), "nonconformanceCount": rejected,
              "sampleCount": data["sampleCount"], "stopSeconds": stop,
              "sampleIntervalSeconds": data["sampleIntervalSeconds"], "checks": checks}
    if "design" in data:
        sha = runpy.run_path(str(Path(__file__).with_name("physical_ai_garment_revision.py")))["canonical_sha"]
        policy_values = {key: job.get(key, {}) for key in ("limits", "panelLimits", "seamLimits", "coverage")}
        policy_values["requiredSeams"] = sorted(job.get("requiredSeams", []))
        report.update(design=data["design"], policySha256=sha(policy_values))
    output, table = "garment-inspection.json", "garment-inspection.csv"
    Path(output).write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    with Path(table).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["scope", "target", "metric", "unit", "comparison", "limit", "observed", "status"],
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(checks)
    return {key: report[key] for key in ("garmentId", "policyId", "verdict", "checkCount", "nonconformanceCount")} | {
        "files": [request.name, output, table]}

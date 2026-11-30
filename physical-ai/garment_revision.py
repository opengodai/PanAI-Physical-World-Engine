"""Compare garment designs using two inspections under the same policy and conditions."""

import csv
import hashlib
import json
from pathlib import Path
import re
import runpy


world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, unique_object = world["record"], world["unique_object"]


def canonical_sha(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Garment revision requires a stable identifier")
    return value


def component_changes(before, after):
    changes = {}
    for name in sorted(before.keys() | after.keys()):
        left, right = before.get(name), after.get(name)
        if left != right:
            state = "added" if left is None else "removed" if right is None else "changed"
            changes[name] = {"status": state, "baseline": left, "candidate": right}
    return changes


def compare_checks(before, after):
    def index(rows):
        result = {}
        for row in rows:
            key = (row["scope"], row["target"], row["metric"])
            if key in result:
                raise ValueError("Inspection checks must be unique within a design")
            result[key] = row
        return result

    baseline, candidate = index(before), index(after)
    rows = []
    for scope, target, metric in sorted(baseline.keys() | candidate.keys()):
        key = (scope, target, metric)
        left, right = baseline.get(key), candidate.get(key)
        state = "added" if left is None else "removed"
        old_value = left["observed"] if left is not None else None
        new_value = right["observed"] if right is not None else None
        if left is not None and right is not None:
            if any(left[field] != right[field] for field in ("limit", "comparison", "unit")):
                raise ValueError("Matching inspection checks disagree on the rule or measurement unit")
            passed_before, passed_after = left["status"] == "pass", right["status"] == "pass"
            if passed_before:
                state = "clear" if passed_after else "regressed"
            else:
                state = "resolved" if passed_after else "persistent"
        rule = right if right is not None else left
        rows.append({"scope": scope, "target": target, "metric": metric, "transition": state,
                     "unit": rule["unit"], "comparison": rule["comparison"], "limit": rule["limit"],
                     "baselineObserved": old_value, "candidateObserved": new_value,
                     "delta": new_value - old_value if old_value is not None and new_value is not None else None,
                     "baselineStatus": left["status"] if left is not None else None,
                     "candidateStatus": right["status"] if right is not None else None})
    return rows


def run_job(_backend, _device, request):
    root_keys = ("schemaVersion", "garmentId", "baselineRevision", "candidateRevision", "baseline", "candidate")
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object), root_keys)
    garment = identifier(job["garmentId"])
    before = identifier(job["baselineRevision"])
    after = identifier(job["candidateRevision"])
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1 or before == after:
        raise ValueError("Use schema version 1 and two distinct garment revision IDs")
    baseline, candidate = job["baseline"], job["candidate"]
    if any(value.get("schema") != "panai.garment-inspection.v1" or value.get("garmentId") != garment
           for value in (baseline, candidate)):
        raise ValueError("Garment revisions require native inspections of the same world garment")
    if any(baseline[key] != candidate[key] for key in ("policyId", "policySha256")):
        raise ValueError("Garment revisions require the same inspection policy and limits")
    original, revised = baseline["design"], candidate["design"]
    if original["conditionsSha256"] != revised["conditionsSha256"]:
        raise ValueError("Garment revisions require matching fixtures, supports, solver, contact and sampling")
    pattern = component_changes(original["patterns"], revised["patterns"])
    materials = component_changes(original["materials"], revised["materials"])
    seams = component_changes(original["seams"], revised["seams"])
    rows = compare_checks(baseline["checks"], candidate["checks"])
    counts = {state: sum(row["transition"] == state for row in rows)
              for state in ("resolved", "regressed", "persistent", "clear", "added", "removed")}
    report = {"schema": "panai.garment-revision.v1", "garmentId": garment,
              "baselineRevision": before, "candidateRevision": after, "policyId": baseline["policyId"],
              "policySha256": baseline["policySha256"], "conditionsSha256": original["conditionsSha256"],
              "baselineVerdict": baseline["verdict"], "candidateVerdict": candidate["verdict"],
              "baselineNonconformanceCount": baseline["nonconformanceCount"],
              "candidateNonconformanceCount": candidate["nonconformanceCount"],
              "patternChanges": pattern, "materialChanges": materials, "seamChanges": seams,
              "transitions": counts, "checks": rows}
    output, table = "garment-revision.json", "garment-revision.csv"
    Path(output).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    with Path(table).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return {"garmentId": garment, "baselineRevision": before, "candidateRevision": after,
            "baselineVerdict": baseline["verdict"], "candidateVerdict": candidate["verdict"],
            "transitions": counts, "changedPatterns": len(pattern), "changedMaterials": len(materials),
            "changedSeams": len(seams), "files": [request.name, output, table]}

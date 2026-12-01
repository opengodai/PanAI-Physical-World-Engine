"""Align immutable observations to archived solver states and score calibration holdouts."""

from datetime import datetime, timedelta, timezone
import math
import re

from panai_world_store import checked, identifier


UNITS = {
    "m": ("length", 1.), "cm": ("length", .01), "mm": ("length", .001),
    "J": ("energy", 1.), "kJ": ("energy", 1000.), "Wh": ("energy", 3600.), "kWh": ("energy", 3600000.),
}


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value):
        raise ValueError("Expected a UTC ISO 8601 timestamp")
    return datetime.fromisoformat(value)


def prepare_observations(values, assets):
    if not isinstance(values, list) or not 1 <= len(values) <= 64:
        raise ValueError("Provide 1 to 64 observations")
    seen, result = set(), []
    for item in values:
        checked(item, ("id", "assetId", "quantity", "unit", "value", "observedAt", "provenance"),
                ("intervalStart", "spaceGlobalId", "designDay"))
        rid, aid = identifier(item["id"]), identifier(item["assetId"])
        if rid in seen or aid not in assets:
            raise ValueError("Observations require distinct IDs and existing world assets")
        seen.add(rid)
        identifier(item["quantity"])
        unit, value = item["unit"], item["value"]
        if not isinstance(unit, str) or not unit.strip() or len(unit) > 32:
            raise ValueError("Invalid observation unit")
        if type(value) not in (int, float) or not -1e100 <= value <= 1e100:
            raise ValueError("Observation value must be finite")
        evidence = checked(item["provenance"], ("kind", "source"))
        if evidence["kind"] not in ("synthetic", "measured") or not isinstance(evidence["source"], str) or not 1 <= len(evidence["source"]) <= 240:
            raise ValueError("Observations require explicit measured or synthetic provenance")
        end = utc(item["observedAt"])
        start = utc(item["intervalStart"]) if "intervalStart" in item else end
        if "intervalStart" in item and start >= end:
            raise ValueError("Observation interval must end after its start")
        if "spaceGlobalId" in item and (not isinstance(item["spaceGlobalId"], str) or
                                      not re.fullmatch(r"[0-3][A-Za-z0-9_$]{21}", item["spaceGlobalId"])):
            raise ValueError("Invalid observation IFC space GlobalId")
        if "designDay" in item:
            identifier(item["designDay"])
            if "spaceGlobalId" not in item:
                raise ValueError("A design-day observation requires an IFC space")
        result.append((item, start, end))
    return result


def converted_value(value, given, expected):
    if given == expected:
        return value
    left, right = UNITS.get(given), UNITS.get(expected)
    if left is None or right is None or left[0] != right[0]:
        return None
    return value * left[1] / right[1]


def verify_clock(sample, input_clock, origin, observation):
    interval = sample.get("interval", {})
    local = interval.get("startLocalStandardTime")
    if local is not None:
        offset = timezone(timedelta(minutes=interval["utcOffsetMinutes"]))
        at = datetime.fromisoformat(local).replace(tzinfo=offset)
        if at - timedelta(seconds=interval["startTimeSeconds"]) != origin:
            return "clock-origin-mismatch"
        return "native-local-standard-time"
    if input_clock is not None:
        return "native-utc-origin" if utc(input_clock) == origin else "clock-origin-mismatch"
    if observation["provenance"]["kind"] == "measured":
        return "clock-origin-unverified"
    return "declared-synthetic-clock"


def align_observation(record, origin, sample_for):
    observation, start, end = record
    left, right = (date - origin for date in (start, end))
    left, right = left.total_seconds(), right.total_seconds()
    row = {"observation": observation, "status": "out-of-range"}
    if left < 0:
        return row
    elapsed = (left + right) / 2
    try:
        sample, input_clock = sample_for(observation, elapsed)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return {**row, "status": "prediction-rejected", "detail": str(error)[:300]}
    status = sample["status"]
    if status not in ("sampled", "interval"):
        return {**row, "status": status}
    row["source"] = sample["source"]
    interval = "intervalStart" in observation
    if ("interval" if interval else "sampled") != status or type(sample.get("value")) not in (int, float):
        return {**row, "status": "temporal-kind-mismatch"}
    if interval and (sample["statistic"] != "sum" or
                     (sample["interval"]["startTimeSeconds"], sample["interval"]["endTimeSeconds"]) != (left, right)):
        return {**row, "status": "interval-mismatch"}
    clock = verify_clock(sample, input_clock, origin, observation)
    if clock.startswith("clock-origin-"):
        return {**row, "status": clock}
    value = converted_value(observation["value"], observation["unit"], sample["unit"])
    if value is None:
        return {**row, "status": "unit-mismatch", "simulationUnit": sample["unit"]}
    if not math.isfinite(sample["value"]) or not math.isfinite(value):
        return {**row, "status": "prediction-rejected", "detail": "Nonfinite prediction or conversion"}
    return {**row, "status": "aligned", "clockEvidence": clock, "unit": sample["unit"],
            "observed": value, "predicted": sample["value"], "residual": sample["value"] - value,
            **({"interval": sample["interval"]} if interval else {"sampleTimeSeconds": sample["sampleTimeSeconds"]})}


def selector(observation):
    return tuple(observation.get(key) for key in ("assetId", "quantity", "spaceGlobalId", "designDay"))


def residual_metrics(rows):
    if not rows or any(row["status"] != "aligned" for row in rows):
        return None
    residuals = [row["residual"] for row in rows]
    count = len(residuals)
    return {"count": count, "unit": rows[0]["unit"], "bias": math.fsum(residuals) / count,
            "mae": math.fsum(map(abs, residuals)) / count, "rmse": math.hypot(*residuals) / math.sqrt(count)}


def replay(values, origin, sample_for):
    rows = [align_observation(value, origin, sample_for) for value in values]
    groups, counts = {}, {}
    for row in rows:
        status = row["status"]
        counts[status] = counts.get(status, 0) + 1
        if status == "aligned":
            key = (*selector(row["observation"]), row["unit"])
            groups.setdefault(key, []).append(row)
    summaries = [{"assetId": key[0], "quantity": key[1], "spaceGlobalId": key[2], "designDay": key[3],
                  **residual_metrics(matches)} for key, matches in groups.items()]
    return {"rows": rows, "statusCounts": counts, "summaries": summaries}


def split_observations(values, training, validation):
    if not isinstance(training, list) or not isinstance(validation, list) or min(len(training), len(validation)) < 2:
        raise ValueError("Calibration requires at least two training and two validation observations")
    by_id = {item["id"]: (item, start, stop) for item, start, stop in values}
    train_ids, holdout_ids = set(map(identifier, training)), set(map(identifier, validation))
    if (len(train_ids) != len(training) or len(holdout_ids) != len(validation) or train_ids & holdout_ids
            or train_ids | holdout_ids != by_id.keys()):
        raise ValueError("Calibration must partition its observations into distinct training and validation sets")
    if len({selector(item) for item, _, _ in values}) != 1:
        raise ValueError("One calibration fits one asset, quantity and solver selector")
    train = [by_id[rid] for rid in training]
    holdout = [by_id[rid] for rid in validation]
    last_train = max(stop for _, _, stop in train)
    if last_train >= min(start for _, start, _ in holdout):
        raise ValueError("Validation must start strictly after the training observations")
    return train, holdout


def calibrate(candidates, baseline, train, holdout, origin, sampler):
    rows = []
    for candidate in candidates:
        record = {"id": candidate["id"], "values": candidate["values"], "eligible": candidate.get("feasible") is True}
        if record["eligible"]:
            report = replay(train, origin, sampler(candidate["id"]))
            record.update(training=report, trainingMetrics=residual_metrics(report["rows"]),
                          inputSource=candidate["inputSource"])
        rows.append(record)
    eligible = [row for row in rows if row["eligible"]]
    result = {"status": "infeasible", "selectedId": None, "baselineId": baseline, "candidates": rows}
    if not eligible:
        return result
    if any(row["trainingMetrics"] is None for row in eligible):
        return {**result, "status": "incomplete"}
    if len({row["trainingMetrics"]["unit"] for row in eligible}) != 1:
        raise ValueError("Eligible calibration candidates must publish a common simulation unit")
    ranked = sorted(eligible, key=lambda item: (item["trainingMetrics"]["rmse"], item["id"]))
    for index, item in enumerate(ranked, 1):
        item["rank"] = index
    selected = ranked[0]["id"]
    checks = {}
    for name, candidate in (("baseline", baseline), ("selected", selected)):
        report = replay(holdout, origin, sampler(candidate))
        checks[name] = {"candidateId": candidate, "alignment": report, "metrics": residual_metrics(report["rows"])}
    complete = all(check["metrics"] is not None for check in checks.values())
    if complete and checks["baseline"]["metrics"]["unit"] != checks["selected"]["metrics"]["unit"]:
        raise ValueError("Validation predictions must share a common simulation unit")
    assessed = {"status": "calibrated" if complete else "incomplete", "selectedId": selected, "validation": checks}
    if complete:
        assessed["validationRmseDelta"] = checks["selected"]["metrics"]["rmse"] - checks["baseline"]["metrics"]["rmse"]
    return {**result, **assessed}

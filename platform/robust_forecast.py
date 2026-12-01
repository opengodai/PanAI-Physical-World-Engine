"""Propagate observation-admissible native candidates without a probability model."""

from copy import deepcopy

from panai_branch_search import METRICS, OPERATORS, bounded_number, enumerate_forcing, metric_value, validate_metric
from panai_world_store import checked, identifier


MAX_CASES = 32


def compile_robust_search(body, calibration, variables):
    checked(body, ("projectId", "calibrationId", "fitTolerance", "steps", "forcing", "transfer", "metrics", "constraints",
                   "actionVariables", "objective"))
    inputs = {key: value for key, value in body.items() if key not in ("actionVariables", "objective")}
    plan = compile_policy(inputs, calibration, variables)
    objective = body["objective"]
    validate_metric(objective, objective=True)
    variants, assignments = enumerate_forcing(body["forcing"], body["actionVariables"], "plan")
    replacements = {(entry["participant"], index, entry["field"]) for entry in plan["transfer"]
                    if entry["mode"] == "replace-valve-opening" for index in entry["periodIndices"]}
    if any((entry["participant"], entry["periodIndex"], entry["field"]) in replacements for entry in body["actionVariables"]):
        raise ValueError("A planning variable cannot be overwritten by a calibrated forcing transfer")
    count = len(variants) * sum(member["included"] for member in plan["ensemble"])
    if count > MAX_CASES:
        raise ValueError(f"Robust search requires {count} native cases; limit is {MAX_CASES}")
    actions = [{"id": action["id"], "values": assignments[action["id"]], "commonForcing": action["forcing"],
                "cases": []} for action in variants]
    return {**plan, "objective": objective, "actionVariables": body["actionVariables"],
            "actions": actions, "caseCount": count}


def compile_policy(body, calibration, variables):
    checked(body, ("projectId", "calibrationId", "fitTolerance", "steps", "forcing", "transfer", "metrics", "constraints"))
    fit = checked(body["fitTolerance"], ("unit", "maximumAbsoluteResidual"))
    threshold = bounded_number(fit["maximumAbsoluteResidual"], 0, 1e100)
    if type(body["steps"]) is not int or not 1 <= body["steps"] <= 10000:
        raise ValueError("Forecast step count must be between 1 and 10000")
    if not isinstance(body["forcing"], dict):
        raise ValueError("Provide a common future forcing template")
    ensemble = []
    for row in calibration["candidates"]:
        entry = {"id": row["id"], "values": row["values"], "included": False}
        if not row["eligible"]:
            entry["reason"] = "native-constraints"
        else:
            training = row["trainingMetrics"]
            if training["unit"] != fit["unit"]:
                raise ValueError("Fit tolerance must use the canonical training residual unit")
            maximum = max(abs(sample["residual"]) for sample in row["training"]["rows"])
            entry.update(maximumAbsoluteResidual=maximum, included=maximum <= threshold)
            if not entry["included"]:
                entry["reason"] = "fit-tolerance"
        ensemble.append(entry)
    if not any(entry["included"] for entry in ensemble):
        raise ValueError("No physically eligible calibration candidate meets the fit tolerance")
    transfer = compile_transfer(body["transfer"], variables, body["forcing"])
    metrics, constraints = body["metrics"], body["constraints"]
    if not isinstance(metrics, list) or not 1 <= len(metrics) <= 16:
        raise ValueError("Select 1 to 16 forecast metrics")
    if not isinstance(constraints, list) or not 1 <= len(constraints) <= 16:
        raise ValueError("Select 1 to 16 hard forecast constraints")
    for spec in metrics:
        checked(spec, ("id", "metric", "unit", "target"))
        identifier(spec["id"])
        identifier(spec["target"])
        name = identifier(spec["metric"])
        if name not in METRICS or spec["unit"] != METRICS[name][2]:
            raise ValueError("Forecast metric is unknown or has an incompatible unit")
    for spec in constraints:
        validate_metric(spec)
    for group in (metrics, constraints):
        if len({spec["id"] for spec in group}) != len(group):
            raise ValueError("Forecast metric and constraint IDs must be distinct within each group")
    return {"fitTolerance": fit, "ensemble": ensemble, "transfer": transfer, "commonForcing": body["forcing"],
            "metrics": metrics, "constraints": constraints, "bestFitId": calibration["selectedId"]}


def compile_transfer(specs, variables, template):
    if not isinstance(specs, list) or len(specs) != len(variables):
        raise ValueError("Choose an explicit future mapping or state-only for every calibrated variable")
    indexed = {spec["id"]: spec for spec in variables}
    used, destinations, result = set(), set(), []
    for spec in specs:
        checked(spec, ("variable", "mode"), ("periodIndices",))
        key, mode = identifier(spec["variable"]), spec["mode"]
        if key not in indexed or key in used:
            raise ValueError("Parameter transfer must select each calibrated variable once")
        used.add(key)
        variable = indexed[key]
        participant, field = variable["participant"], variable["field"]
        if mode == "state-only":
            if "periodIndices" in spec:
                raise ValueError("State-only parameters do not select future forcing periods")
            result.append(dict(spec))
            continue
        expected = "add-to-inflow" if field == "inflowM3PerHour" else "replace-valve-opening"
        periods, places = template.get(participant), spec.get("periodIndices")
        if (mode != expected or not isinstance(periods, list) or not isinstance(places, list) or not places
                or any(type(index) is not int or not 0 <= index < len(periods) for index in places)):
            raise ValueError(f"Invalid future forcing mapping for {key}")
        for index in places:
            address = (participant, index, field)
            if address in destinations:
                raise ValueError("Calibrated variables cannot target the same future forcing slot")
            destinations.add(address)
        result.append({**spec, "participant": participant, "field": field, "unit": variable["unit"]})
    return result


def validate_forecast_targets(plan, template):
    tanks = {entry["assetId"] for entry in template["participants"].values() if "forcing" in entry}
    interfaces = {item["id"] for item in template.get("interfaceBalances", ())}
    specs = [*plan["metrics"], *plan["constraints"]]
    if "objective" in plan:
        specs.append(plan["objective"])
    for spec in specs:
        section = METRICS[spec["metric"]][0]
        if spec["target"] not in (tanks if section == "water" else interfaces):
            raise ValueError(f"Forecast target {spec['target']} does not publish {spec['metric']}")


def apply_forecast(plan, values, common_forcing=None):
    forcing = deepcopy(plan["commonForcing"] if common_forcing is None else common_forcing)
    for spec in plan["transfer"]:
        if spec["mode"] == "state-only":
            continue
        value = values[spec["variable"]]
        for index in spec["periodIndices"]:
            period = forcing[spec["participant"]][index]
            field = spec["field"]
            if spec["mode"] == "add-to-inflow":
                period[field] += value
            else:
                period[field] = value
    return forcing


def forecast_report(job, rows, plan, read_metric=metric_value):
    calculated, candidates = [], []
    for item in rows:
        record = dict(item)
        if "accounts" in item:
            accounts = item["accounts"]
            try:
                checks = []
                for spec in plan["constraints"]:
                    actual, value = read_metric(accounts, spec), spec["value"]
                    margin = value - actual if spec["operator"] == "<=" else actual - value
                    checks.append({**spec, "actual": actual, "margin": margin,
                                   "passed": OPERATORS[spec["operator"]](actual, value)})
                values = {spec["id"]: read_metric(accounts, spec) for spec in plan["metrics"]}
                record.update(metrics=values, constraints=checks, feasible=all(check["passed"] for check in checks))
                calculated.append(record)
            except ValueError as error:
                record["evaluationError"] = str(error)
        candidates.append(record)
    terminal = job["state"] in ("succeeded", "failed", "cancelled", "blocked")
    complete = terminal and len(calculated) == len(candidates)
    envelopes, worst = [], []
    if calculated:
        for spec in plan["metrics"]:
            key = spec["id"]
            left = min(calculated, key=lambda item: (item["metrics"][key], item["id"]))
            right = max(calculated, key=lambda item: (item["metrics"][key], item["id"]))
            envelopes.append({**spec, "minimum": left["metrics"][key], "maximum": right["metrics"][key],
                              "minimumCandidate": left["id"], "maximumCandidate": right["id"]})
        for index, spec in enumerate(plan["constraints"]):
            item = min(calculated, key=lambda row: (row["constraints"][index]["margin"], row["id"]))
            worst.append({**item["constraints"][index], "worstCandidate": item["id"],
                          "allSatisfied": all(row["constraints"][index]["passed"] for row in calculated) if complete else None})
    return {"jobId": job["id"], "worldRevision": job["worldRevision"], "state": job["state"],
            "status": "complete" if complete else ("incomplete" if terminal else "running"),
            "robustFeasible": all(row["feasible"] for row in calculated) if complete else None,
            "evaluatedCount": len(calculated), "candidateCount": len(candidates), "plan": plan, "candidates": candidates,
            "envelopes": envelopes, "worstConstraints": worst}


def robust_search_report(job, cases, plan, read_metric=metric_value):
    results, eligible = [], []
    objective = plan["objective"]
    minimizing = objective["direction"] == "minimize"
    for action in plan["actions"]:
        rows = [cases[item["nodeId"]] for item in action["cases"]]
        report = forecast_report(job, rows, plan, read_metric)
        entry = {key: report[key] for key in ("status", "robustFeasible", "evaluatedCount", "candidateCount",
                                              "candidates", "envelopes", "worstConstraints")}
        entry.update(id=action["id"], values=action["values"], worstObjective=None)
        if entry["status"] == "complete":
            try:
                for row in entry["candidates"]:
                    row["objectiveValue"] = read_metric(row["accounts"], objective)
                scale = -1 if minimizing else 1
                worst = min(entry["candidates"], key=lambda row: (scale * row["objectiveValue"], row["id"]))
                entry["worstObjective"] = {"value": worst["objectiveValue"], "candidateId": worst["id"],
                                           "nodeId": worst["nodeId"], "unit": objective["unit"]}
                if entry["robustFeasible"]:
                    eligible.append(entry)
            except ValueError as error:
                entry.update(status="incomplete", robustFeasible=None, evaluationError=str(error))
        results.append(entry)
    terminal = job["state"] in ("succeeded", "failed", "cancelled", "blocked")
    complete = terminal and all(action["status"] == "complete" for action in results)
    if complete:
        scale = 1 if minimizing else -1
        eligible.sort(key=lambda action: (scale * action["worstObjective"]["value"], action["id"]))
        for rank, action in enumerate(eligible, 1):
            action["rank"] = rank
    return {"jobId": job["id"], "worldRevision": job["worldRevision"], "state": job["state"],
            "status": ("solved" if eligible else "infeasible") if complete else ("incomplete" if terminal else "running"),
            "winnerId": eligible[0]["id"] if complete and eligible else None, "caseCount": plan["caseCount"],
            "evaluatedCount": sum(entry["evaluatedCount"] for entry in results), "plan": plan, "actions": results}

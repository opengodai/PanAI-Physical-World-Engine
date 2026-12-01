"""Bounded deterministic searches over checkpoint-branch forcing."""

from copy import deepcopy
from decimal import Decimal
from itertools import product
import math
from operator import ge, le

from panai_world_store import checked, identifier


MAX_CANDIDATES = 16
VARIABLES = {"inflowM3PerHour": ("m3/h", 1e6), "valveOpenFraction": ("1", 1.)}
METRICS = {
    "water-delivered": ("water", "deliveredM3", "m3", "interval-sum"),
    "water-unmet": ("water", "unmetM3", "m3", "interval-sum"),
    "water-inflow": ("water", "naturalInM3", "m3", "interval-sum"),
    "tank-minimum-level": ("water", "minimumLevelM", "m", "minimum-over-interval"),
    "pump-energy": ("water", "pumpConsumedWh", "Wh", "interval-sum"),
    "battery-energy": ("electrical", "batterySuppliedWh", "Wh", "interval-sum"),
    "unserved-electricity": ("electrical", "unservedWh", "Wh", "interval-sum"),
    "maximum-window-power": ("electrical", "maximumWindowMeanSuppliedW", "W", "maximum-window-mean"),
}
OPERATORS = {"<=": le, ">=": ge}


def metrics_metadata():
    return {name: {"targetKind": "asset" if section == "water" else "interface",
                   "unit": unit, "timeKind": time_kind}
            for name, (section, _, unit, time_kind) in METRICS.items()}


def bounded_number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Expected a numeric search value between {low} and {high}")
    return value


def variable_values(values, upper, *, lower=0.):
    if isinstance(values, list):
        if not 2 <= len(values) <= MAX_CANDIDATES:
            raise ValueError("A search variable requires 2 to 16 values")
        result = sorted(bounded_number(value, lower, upper) for value in values)
    else:
        checked(values, ("minimum", "maximum", "step"))
        start = Decimal(str(bounded_number(values["minimum"], lower, upper)))
        stop = Decimal(str(bounded_number(values["maximum"], lower, upper)))
        step = Decimal(str(bounded_number(values["step"], 1e-12, upper - lower)))
        if stop < start + step or stop >= start + MAX_CANDIDATES * step:
            raise ValueError("A search range must enumerate 2 to 16 values")
        count = int((stop - start) // step) + 1
        result = [float(start + index * step) for index in range(count)]
    if len(set(result)) != len(result):
        raise ValueError("Search variable values must be distinct")
    return result


def validate_metric(spec, objective=False):
    fields = ("direction",) if objective else ("id", "operator", "value")
    checked(spec, ("metric", "target", "unit", *fields))
    metric = identifier(spec["metric"])
    identifier(spec["target"])
    if metric not in METRICS or spec["unit"] != METRICS[metric][2]:
        raise ValueError(f"Unknown metric or incompatible unit for {metric}")
    if objective:
        if spec["direction"] not in ("minimize", "maximize"):
            raise ValueError("Objective direction must be minimize or maximize")
    else:
        identifier(spec["id"])
        if spec["operator"] not in ("<=", ">="):
            raise ValueError("Constraint operator must be <= or >=")
        bounded_number(spec["value"], -1e12, 1e12)


def compile_search(body):
    checked(body, ("source", "worldRevision", "steps", "forcing", "variables", "constraints", "objective"))
    template, specs, constraints = body["forcing"], body["variables"], body["constraints"]
    if not isinstance(constraints, list) or not 1 <= len(constraints) <= 16:
        raise ValueError("Declare 1 to 16 hard constraints")
    validate_metric(body["objective"], objective=True)
    for constraint in constraints:
        validate_metric(constraint)
    if len({constraint["id"] for constraint in constraints}) != len(constraints):
        raise ValueError("Constraint IDs must be distinct")
    variants, assignments = enumerate_forcing(template, specs, "candidate")
    plan = {"objective": body["objective"], "constraints": constraints, "variables": specs,
            "assignments": assignments, "candidateCount": len(variants)}
    return {**{key: body[key] for key in ("source", "worldRevision", "steps")},
            "baseline": variants[0]["id"], "branches": variants}, plan


def enumerate_forcing(template, specs, prefix):
    if not isinstance(template, dict) or not isinstance(specs, list) or not 1 <= len(specs) <= 4:
        raise ValueError("Declare future forcing and 1 to 4 search variables")
    axes, ids, addresses = [], set(), set()
    for spec in specs:
        checked(spec, ("id", "participant", "periodIndex", "field", "unit", "values"))
        name, participant, field = (identifier(spec[key]) for key in ("id", "participant", "field"))
        period, periods = spec["periodIndex"], template.get(participant)
        address = (participant, period, field)
        if (type(period) is not int or not isinstance(periods, list) or not 0 <= period < len(periods)
                or not isinstance(periods[period], dict) or field not in VARIABLES or spec["unit"] != VARIABLES[field][0]):
            raise ValueError(f"Unknown forcing slot or incompatible unit for search variable {name}")
        if name in ids or address in addresses:
            raise ValueError("Search variables must have distinct IDs and forcing slots")
        ids.add(name)
        addresses.add(address)
        axes.append((name, address, variable_values(spec["values"], VARIABLES[field][1])))
    assignments = grid_assignments([(name, axis) for name, _, axis in axes], prefix)
    variants = []
    for branch, selected in assignments.items():
        forcing = deepcopy(template)
        for name, (participant, period, field), _ in axes:
            forcing[participant][period][field] = selected[name]
        variants.append({"id": branch, "forcing": forcing})
    return variants, assignments


def grid_assignments(axes, prefix):
    count = math.prod(len(axis) for _, axis in axes)
    if count > MAX_CANDIDATES:
        raise ValueError(f"Search grid has {count} candidates; limit is {MAX_CANDIDATES}")
    return {f"{prefix}-{index:02d}": dict(zip((name for name, _ in axes), combination, strict=True))
            for index, combination in enumerate(product(*(axis for _, axis in axes)), 1)}


def validate_targets(plan, template):
    tanks = {entry["assetId"] for entry in template["participants"].values() if "forcing" in entry}
    interfaces = {item["id"] for item in template.get("interfaceBalances", ())}
    for spec in (plan["objective"], *plan["constraints"]):
        section = METRICS[spec["metric"]][0]
        if spec["target"] not in (tanks if section == "water" else interfaces):
            raise ValueError(f"Search target {spec['target']} does not publish {spec['metric']}")


def metric_value(accounts, spec):
    section, column, _, _ = METRICS[spec["metric"]]
    try:
        value = accounts[section][spec["target"]][column]
    except KeyError as error:
        raise ValueError(f"Archive omits {spec['metric']} for {spec['target']}") from error
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("A search candidate produced an invalid metric")
    return value


def rank_search(comparison, plan):
    candidates, feasible = [], []
    objective = plan["objective"]
    for branch in comparison["branches"]:
        record = {**branch, "values": plan["assignments"][branch["id"]]}
        if "accounts" in branch:
            accounts = branch["accounts"]
            try:
                checks = []
                for spec in plan["constraints"]:
                    actual = metric_value(accounts, spec)
                    limit = spec["value"]
                    margin = limit - actual if spec["operator"] == "<=" else actual - limit
                    checks.append({**spec, "actual": actual, "margin": margin,
                                   "passed": OPERATORS[spec["operator"]](actual, limit)})
                record.update(objectiveValue=metric_value(accounts, objective), constraints=checks,
                              feasible=all(check["passed"] for check in checks))
                if record["feasible"]:
                    feasible.append(record)
            except ValueError as error:
                record["evaluationError"] = str(error)
        candidates.append(record)
    terminal = comparison["state"] in ("succeeded", "failed", "cancelled", "blocked")
    complete = terminal and all("feasible" in candidate for candidate in candidates)
    direction = 1 if objective["direction"] == "minimize" else -1
    feasible.sort(key=lambda item: (direction * item["objectiveValue"], item["id"]))
    for index, record in enumerate(feasible, 1):
        record["rank"] = index
    status = ("solved" if feasible else "infeasible") if complete else ("incomplete" if terminal else "running")
    return {"jobId": comparison["jobId"], "worldRevision": comparison["worldRevision"], "state": comparison["state"],
            "status": status, "winnerId": feasible[0]["id"] if complete and feasible else None,
            "source": comparison["plan"]["source"], "startSeconds": comparison["plan"]["startSeconds"],
            "stopSeconds": comparison["plan"]["stopSeconds"], "plan": plan, "candidates": candidates}

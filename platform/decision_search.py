"""Plan and evaluate registered native solver decisions through the common search."""

from copy import deepcopy
import math

from panai_branch_search import bounded_number, grid_assignments, variable_values
from panai_observation_replay import utc
from panai_robust_forecast import MAX_CASES
from panai_world_store import checked, identifier


def compile_native_decision(body, registration):
    checked(body, ("solver", "projectId", "worldRevision", "sources", "actionVariables", "metrics", "constraints", "objective"))
    members = body["sources"]
    if not isinstance(members, list) or not 1 <= len(members) <= 8:
        raise ValueError("Provide 1 to 8 archived native decision sources")
    references = []
    for item in members:
        checked(item, ("jobId", "nodeId"))
        references.append((identifier(item["jobId"]), identifier(item["nodeId"])))
    if len(set(references)) != len(references):
        raise ValueError("Native decision sources must be distinct")
    variables = body["actionVariables"]
    if not isinstance(variables, list) or not 1 <= len(variables) <= 4:
        raise ValueError("Declare 1 to 4 native action variables")
    axes, mappings, occupied = [], {}, set()
    for item in variables:
        checked(item, ("id", "variable", "unit", "values"), ("periodIndex",))
        name, variable = identifier(item["id"]), identifier(item["variable"])
        spec = registration["variables"].get(variable)
        if not spec or item["unit"] != spec["unit"]:
            raise ValueError(f"Native variable {variable} is unavailable or uses a different unit")
        path = tuple(spec["path"])
        index = item.get("periodIndex")
        if "*" in path:
            if type(index) is not int or not 0 <= index <= 127:
                raise ValueError("Indexed native variables need a valid periodIndex")
        elif "periodIndex" in item:
            raise ValueError("This native variable is scalar")
        path = tuple(index if field == "*" else field for field in path)
        if name in mappings or path in occupied:
            raise ValueError("Native action variable IDs and target fields must be distinct")
        occupied.add(path)
        axes.append((name, variable_values(item["values"], spec["maximum"], lower=spec["minimum"])))
        mappings[name] = (path, spec)
    grid = grid_assignments(axes, "plan")
    cases = len(grid) * len(references)
    if cases > MAX_CASES:
        raise ValueError(f"Native decision requires {cases} cases; limit is {MAX_CASES}")
    metrics, constraints, objective = body["metrics"], body["constraints"], body["objective"]
    for group, role in ((metrics, "metric"), (constraints, "constraint")):
        if not isinstance(group, list) or not 1 <= len(group) <= 16:
            raise ValueError(f"Select 1 to 16 native {role}s")
        for spec in group:
            check_quantity(spec, registration, role)
        if len({spec["id"] for spec in group}) != len(group):
            raise ValueError(f"Native {role} IDs must be distinct")
    check_quantity(objective, registration, "objective")
    return {"actions": [{"id": name, "values": values, "cases": []} for name, values in grid.items()],
            "metrics": metrics, "constraints": constraints, "objective": objective, "actionVariables": variables,
            "caseCount": cases}, mappings


def check_quantity(spec, registration, role):
    extra = {"metric": ("id",), "constraint": ("id", "operator", "value"), "objective": ("direction",)}[role]
    checked(spec, ("metric", "target", "unit", *extra))
    name = identifier(spec["metric"])
    identifier(spec["target"])
    if name not in registration["metrics"] or spec["unit"] != registration["metrics"][name]["unit"]:
        raise ValueError(f"Native metric {name} is unavailable or uses a different unit")
    if "id" in spec:
        identifier(spec["id"])
    if role == "constraint":
        if spec["operator"] not in ("<=", ">="):
            raise ValueError("Constraint operator must be <= or >=")
        bounded_number(spec["value"], -1e12, 1e12)
    if role == "objective" and spec["direction"] not in ("minimize", "maximize"):
        raise ValueError("Objective direction must be minimize or maximize")


def native_value(payload, path):
    value = payload
    try:
        for field in path:
            value = value[field]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("Archived native input omits a registered planning field") from error
    return value


def schedule_layout(payload, mappings):
    result = {}
    for name, (path, spec) in mappings.items():
        value = native_value(payload, path)
        bounded_number(value, spec["minimum"], spec["maximum"])
        if "durationField" in spec:
            offset = next(index for index, key in enumerate(path) if type(key) is int)
            periods = native_value(payload, path[:offset])
            if not isinstance(periods, list):
                raise ValueError("Native planning windows require an indexed schedule")
            result[name] = [native_value(period, (spec["durationField"],)) for period in periods]
    return result


def apply_native_values(payload, mappings, values):
    result = deepcopy(payload)
    for name, value in values.items():
        path, _ = mappings[name]
        native_value(result, path[:-1])[path[-1]] = value
    return result


def decision_metric_value(report, spec):
    try:
        value = report["targets"][spec["target"]][spec["metric"]]
    except KeyError as error:
        raise ValueError(f"Native archive omits {spec['metric']} for {spec['target']}") from error
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Native decision metric is not finite")
    return value


def validate_decision_report(report, registration, plan):
    checked(report, ("schema", "startAt", "horizonSeconds", "targets"))
    if report["schema"] != registration["receipt"]["schema"] or type(report["horizonSeconds"]) is not int or report["horizonSeconds"] <= 0:
        raise ValueError("Invalid native decision clock or metric schema")
    utc(report["startAt"])
    for spec in (*plan["metrics"], *plan["constraints"], plan["objective"]):
        decision_metric_value(report, spec)
    return {"startAt": report["startAt"], "horizonSeconds": report["horizonSeconds"]}

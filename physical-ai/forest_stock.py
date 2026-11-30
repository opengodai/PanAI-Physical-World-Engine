"""Estimate woody forest stock using a configured USDA Forest Service FSvolLib executable."""

import csv
from datetime import date
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))
METRES_PER_FOOT = .3048
CENTIMETRES_PER_INCH = 2.54
KG_PER_POUND = .45359237
STOCK_FIELDS = ("representedTrees", "basalAreaM2", "stemVolumeM3", "merchantableWoodM3", "woodyDryBiomassKg", "foliageDryKg",
                "woodyCarbonKg")


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer from {lower} to {upper}")
    return value


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Forest stock needs stable plot and sample tree IDs")
    return value


def run_job(backend, _device, request):
    if backend == "forest-stock-change":
        return compare_inventories(request)
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "standId", "inventoryDate", "areaHa", "fia", "trees"))
    integer(job["schemaVersion"], 1, 1)
    stand = identity(job["standId"])
    label = job["inventoryDate"]
    if not isinstance(label, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", label):
        raise ValueError("Forest inventoryDate must be in YYYY-MM-DD format")
    date.fromisoformat(label)
    area = scalar(job["areaHa"], .0001, 1e6)
    fia = record(job["fia"], ("region", "forest", "district", "ecoRegion"))
    region = integer(fia["region"], 1, 10)
    forest = integer(fia["forest"], 1, 99)
    district = integer(fia["district"], 1, 99)
    eco = fia["ecoRegion"]
    if not isinstance(eco, str) or eco == "0000" or not re.fullmatch(r"[0M]\d{3}", eco):
        raise ValueError("A specific USDA FIA ecoregion is required")
    trees = job["trees"]
    if not isinstance(trees, list) or not 1 <= len(trees) <= 512:
        raise ValueError("Provide 1 to 512 live single-stem tree measurements")
    rows = []
    native_input = []
    seen = set()
    for tree in trees:
        record(tree, ("id", "fiaSpeciesCode", "dbhCm", "heightM"), ("expansionFactor",))
        sample = identity(tree["id"])
        if sample in seen:
            raise ValueError(f"Duplicate sample tree {sample}")
        seen.add(sample)
        code = integer(tree["fiaSpeciesCode"], 1, 999)
        dbh = scalar(tree["dbhCm"], 2.54, 381)
        height = scalar(tree["heightM"], 1.372, 121.92)
        factor = scalar(tree.get("expansionFactor", 1), .000001, 1e6)
        rows.append({"treeId": sample, "fiaSpeciesCode": code, "dbhCm": dbh, "heightM": height,
                     "expansionFactor": factor, "basalAreaM2": math.pi * (dbh / 200) ** 2})
        native_input.append(f"{code} {region} {forest} {district} {eco} "
                            f"{dbh / CENTIMETRES_PER_INCH:.17g} {height / METRES_PER_FOOT:.17g}\n")
    executable = Path(os.environ.get("PANAI_FOREST_STOCK_NATIVE") or
                      Path(__file__).resolve().with_name("panai-forest-stock-native"))
    try:
        native = subprocess.run([executable], input="".join(native_input), text=True,
                                capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("FSvolLib native process could not complete") from error
    if native.returncode:
        raise ValueError(f"FSvolLib rejected the forest inventory: {native.stderr.strip()[:240]}")
    estimates = list(csv.reader(native.stdout.splitlines()))
    if len(estimates) != len(rows):
        raise ValueError("FSvolLib did not return one row per tree")
    for tree, estimate in zip(rows, estimates, strict=True):
        if len(estimate) != 6 or estimate[0] != f"NVB{eco}{tree['fiaSpeciesCode']:03d}":
            raise ValueError("FSvolLib returned a mismatched equation")
        volume, biomass, foliage, carbon, merchantable = map(float, estimate[1:])
        if (not all(math.isfinite(value) for value in (volume, biomass, foliage, carbon, merchantable)) or
                volume <= 0 or not 0 <= merchantable <= volume or foliage < 0 or not 0 < carbon <= biomass):
            raise ValueError("FSvolLib returned invalid estimates")
        tree.update(equation=estimate[0], stemVolumeM3=volume * METRES_PER_FOOT ** 3,
                    merchantableWoodM3=merchantable * METRES_PER_FOOT ** 3,
                    woodyDryBiomassKg=biomass * KG_PER_POUND, foliageDryKg=foliage * KG_PER_POUND,
                    woodyCarbonKg=carbon * KG_PER_POUND)
    totals = {"representedTrees": math.fsum(tree["expansionFactor"] for tree in rows)}
    totals.update({field: math.fsum(tree[field] * tree["expansionFactor"] for tree in rows)
                   for field in STOCK_FIELDS[1:]})
    report = {"schema": "panai.forest-stock.v1", "standId": stand, "inventoryDate": label, "areaHa": area,
              "fia": fia, "model": "USFS-NSVB", "sampleTreeCount": len(rows), "totals": totals,
              "perHa": {field: value / area for field, value in totals.items()}, "trees": rows}
    filename = "forest-stock.json"
    Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    with Path("forest-trees.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return {key: value for key, value in report.items() if key != "trees"} | {
        "files": [request.name, filename, "forest-trees.csv"]}


def read_snapshot(snapshot):
    record(snapshot, ("inventoryDate", "areaHa", "fia", "samples"))
    label = date.fromisoformat(snapshot["inventoryDate"])
    area = scalar(snapshot["areaHa"], .0001, 1e6)
    fia = record(snapshot["fia"], ("region", "forest", "district", "ecoRegion"))
    samples = snapshot["samples"]
    if not isinstance(samples, list) or not 1 <= len(samples) <= 512:
        raise ValueError("Comparison requires forest stock samples")
    rows = {}
    for row in samples:
        if not isinstance(row, list) or len(row) != 5:
            raise ValueError("A stock sample requires ID, species, expansion factor, volume and carbon")
        sample = identity(row[0])
        if sample in rows:
            raise ValueError(f"Duplicate sample tree {sample}")
        rows[sample] = (integer(row[1], 1, 998), scalar(row[2], .000001, 1e6),
                        scalar(row[3], 0, 1e6), scalar(row[4], 0, 1e9))
    return label, area, fia, rows


def compare_inventories(request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "standId", "opening", "closing"))
    integer(job["schemaVersion"], 1, 1)
    stand = identity(job["standId"])
    first_date, area, fia, opening = read_snapshot(job["opening"])
    last_date, last_area, last_fia, closing = read_snapshot(job["closing"])
    if last_date <= first_date or last_area != area or last_fia != fia:
        raise ValueError("Compare increasing dates for the same forest area and FIA model settings")
    categories = {"continuing": [], "entered-inventory": [], "exited-inventory": []}
    changes = []
    for tree_id in sorted(opening.keys() | closing.keys()):
        first, last = opening.get(tree_id), closing.get(tree_id)
        if first and last and first[:2] != last[:2]:
            raise ValueError(f"Sample {tree_id} changed species or expansion factor")
        status = "continuing" if first and last else ("entered-inventory" if last else "exited-inventory")
        weight = (first or last)[1]
        first_volume, first_carbon = first[2:] if first else (0., 0.)
        last_volume, last_carbon = last[2:] if last else (0., 0.)
        change = {"treeId": tree_id, "status": status, "expansionFactor": weight,
                  "stemVolumeChangeM3": (last_volume - first_volume) * weight,
                  "woodyCarbonChangeKg": (last_carbon - first_carbon) * weight}
        categories[status].append(change)
        changes.append(change)
    metrics = ("stemVolumeChangeM3", "woodyCarbonChangeKg")
    totals = {key: math.fsum(row[key] for row in changes) for key in metrics}
    report = {"schema": "panai.forest-stock-change.v1", "standId": stand, "areaHa": area,
              "openingDate": first_date.isoformat(), "closingDate": last_date.isoformat(),
              "change": totals, "changePerHa": {key: value / area for key, value in totals.items()},
              "categories": {status: {"sampleCount": len(rows), **{key: math.fsum(row[key] for row in rows)
                   for key in metrics}} for status, rows in categories.items()}}
    filename = "forest-stock-change.json"
    Path(filename).write_text(json.dumps({**report, "samples": changes}, allow_nan=False,
                                         separators=(",", ":")), encoding="utf-8")
    return {**report, "files": [request.name, filename]}

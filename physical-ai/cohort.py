"""Mass and headcount accounting for a livestock or fish cohort."""
import csv
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re
import runpy

_schema = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (_schema[key] for key in ("record", "scalar", "unique_object"))
resolve_species = runpy.run_path(str(Path(__file__).with_name("physical_ai_species_catalog.py")))["resolve_species"]


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected a cohort count or day in [{low}, {high}]")
    return value


def mass(value, low, high):
    scalar(value, low, high)
    return Decimal(str(value))


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "groupId", "species", "initialCount", "initialMeanMassKg", "periods"),
                 ("movements", "startDate"))
    integer(job["schemaVersion"], 1, 1)
    group = job["groupId"]
    if not isinstance(group, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", group):
        raise ValueError("Expected a stable cohort ID")
    species = resolve_species(job["species"])
    if species["model"] != "cohort":
        raise ValueError("This species does not support animal cohort accounting")
    start_date = job.get("startDate")
    if "startDate" in job:
        if not isinstance(start_date, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", start_date):
            raise ValueError("Cohort startDate must be the first UTC day in YYYY-MM-DD format")
        date.fromisoformat(start_date)
    count = integer(job["initialCount"], 0, 1000000)
    biomass = count * mass(job["initialMeanMassKg"], 0.000001, 3000)
    initial = biomass
    days = 0
    periods = job["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 256:
        raise ValueError("Expected 1 to 256 cohort periods")
    schedule = []
    for period in periods:
        record(period, ("days", "meanGainKgPerHeadDay", "feedKgPerHeadDay"))
        length = integer(period["days"], 1, 3650 - days)
        days += length
        schedule.append((length, mass(period["meanGainKgPerHeadDay"], -100, 100),
                         mass(period["feedKgPerHeadDay"], 0, 250)))
    movements = job.get("movements", [])
    if not isinstance(movements, list) or len(movements) > days:
        raise ValueError("Expected at most one movement record per simulated day")
    transfers = {}
    for movement in movements:
        record(movement, ("day", "removedCount", "addedCount"), ("addedMeanMassKg",))
        day = integer(movement["day"], 1, days)
        if day in transfers:
            raise ValueError("Duplicate cohort movement day")
        removed = integer(movement["removedCount"], 0, 1000000)
        added = integer(movement["addedCount"], 0, 1000000)
        if added and "addedMeanMassKg" not in movement:
            raise ValueError("Added stock requires its mean mass")
        addition = added * mass(movement.get("addedMeanMassKg", 0), 0.000001 if added else 0, 3000)
        transfers[day] = (removed, added, addition)
    feed_total = growth_total = removed_total = added_total = Decimal(0)
    day = 0
    occupancy = []
    aquatic = [] if start_date and species["id"] == "fish" else None
    with Path("cohort-daily.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["day", "count", "biomassKg", "meanMassKg", "feedKg",
                         "growthKg", "addedCount", "removedCount", "addedMassKg", "removedMassKg"])
        writer.writerow([0, count, biomass, biomass / count if count else "", 0, 0, 0, 0, 0, 0])
        for length, gain, feed in schedule:
            for _ in range(length):
                day += 1
                removed, added, addition = transfers.get(day, (0, 0, Decimal(0)))
                if removed > count or count - removed + added > 1000000:
                    raise ValueError("Cohort movement exceeds available stock or capacity")
                loss = (biomass if removed == count else (biomass * removed / count)) if removed else Decimal(0)
                count += added - removed
                start_mass = biomass - loss + addition
                occupancy.append([count, float(start_mass)])
                daily_gain, daily_feed = gain * count, feed * count
                biomass = start_mass + daily_gain
                if count and biomass <= 0:
                    raise ValueError("Configured growth produced a nonpositive active cohort mass")
                if aquatic is not None:
                    aquatic.append([float(start_mass), float(biomass), float(daily_feed)])
                growth_total += daily_gain
                feed_total += daily_feed
                added_total += addition
                removed_total += loss
                writer.writerow([day, count, biomass, biomass / count if count else "", daily_feed, daily_gain,
                                 added, removed, addition, loss])
    Path("cohort-occupancy.json").write_text(json.dumps({"schema": "panai.cohort-occupancy.v1",
        "groupId": group, "speciesId": species["id"], "days": occupancy}, allow_nan=False), encoding="utf-8")
    files = [request.name, "cohort-daily.csv", "cohort-occupancy.json"]
    if aquatic is not None:
        filename = "cohort-aquatic-load.json"
        Path(filename).write_text(json.dumps({"schema": "panai.cohort-aquatic-load.v1", "groupId": group,
            "speciesId": species["id"], "dayBoundary": "UTC", "startDate": start_date, "days": aquatic},
            allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    return {"schemaVersion": 1, "groupId": group, "speciesId": species["id"], "days": days,
            "initialBiomassKg": float(initial), "finalCount": count, "finalBiomassKg": float(biomass),
            "feedKg": float(feed_total), "growthKg": float(growth_total), "addedMassKg": float(added_total),
            "removedMassKg": float(removed_total), "files": files}

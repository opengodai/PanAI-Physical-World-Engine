"""Run a named field's daily weather and irrigation through AquaCrop-OSPy."""
from datetime import date, timedelta
import csv
import json
import math
from pathlib import Path
import re
import runpy

_validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record = _validation["record"]
scalar = _validation["scalar"]
unique_object = _validation["unique_object"]
resolve_species = runpy.run_path(str(Path(__file__).with_name("physical_ai_species_catalog.py")))["resolve_species"]

CORE_PARAMETERS = {
    "CropType": (1, 3), "PlantMethod": (0, 1), "CalendarType": (1, 2),
    "Emergence": (1, 10000), "MaxRooting": (1, 10000), "Senescence": (1, 10000),
    "Maturity": (1, 10000), "HIstart": (0, 10000), "Flowering": (0, 10000), "YldForm": (1, 10000),
    "Tbase": (-25, 50), "Tupp": (-10, 65), "Zmin": (0.01, 10), "Zmax": (0.01, 10),
    "PlantPop": (1, 100000000), "SeedSize": (0.01, 10000), "CCx": (0.01, 1),
    "CDC": (0.00001, 2), "CGC": (0.00001, 2), "Kcb": (0.01, 5), "WP": (0.01, 500), "HI0": (0.01, 1),
    "Aer": (0, 100), "GDD_lo": (-9, 100), "GDD_up": (-9, 100), "GDDmethod": (1, 3),
    "SxBotQ": (0, 1), "SxTopQ": (0, 1), "Tmax_lo": (-25, 80), "Tmax_up": (-25, 80),
    "Tmin_lo": (-50, 60), "Tmin_up": (-50, 60), "WPy": (0, 100), "YldWC": (0, 100),
    "a_HI": (-100, 100), "b_HI": (-100, 100), "dHI0": (-100, 100), "dHI_pre": (-100, 100),
    "exc": (0, 1000), "fage": (0, 100), "fshape_r": (-20, 20), "fsink": (0, 1),
    **{key: (0, 1) for key in ("Determinant", "ETadj", "PolColdStress", "PolHeatStress", "SwitchGDD", "TrColdStress")},
    **{f"{key}{stage}": (0, 1) for key in ("p_up", "p_lo") for stage in range(1, 5)},
    **{f"fshape_w{stage}": (-20, 20) for stage in range(1, 5)},
}
DAY_PARAMETERS = ("Emergence", "MaxRooting", "Senescence", "Maturity", "HIstart", "Flowering", "YldForm")
INTEGER_PARAMETERS = ("CropType", "PlantMethod", "CalendarType", "GDDmethod", "Determinant", "ETadj",
                      "PolColdStress", "PolHeatStress", "SwitchGDD", "TrColdStress")


def crop_parameters(value):
    record(value, ("source", "version", "values"))
    for key in ("source", "version"):
        if not isinstance(value[key], str) or not value[key].strip() or len(value[key]) > 240:
            raise ValueError("Expected nonempty crop parameter provenance")
    values = record(value["values"], tuple(CORE_PARAMETERS))
    params = {key: scalar(values[key], *bounds) for key, bounds in CORE_PARAMETERS.items()}
    for key in INTEGER_PARAMETERS:
        if type(values[key]) is not int:
            raise ValueError(f"{key} must be an integer")
        params[key] = values[key]
    if (not params["Emergence"] <= params["MaxRooting"] <= params["Maturity"] or
            not params["Emergence"] <= params["Senescence"] <= params["Maturity"] or
            params["HIstart"] > params["Maturity"] or
            params["Tbase"] >= params["Tupp"] or params["Zmin"] > params["Zmax"] or
            any(params[f"p_up{i}"] > params[f"p_lo{i}"] for i in range(1, 5)) or
            params["PlantPop"] * params["SeedSize"] * 1e-8 > params["CCx"]):
        raise ValueError("Inconsistent crop timing, temperature or rooting parameters")
    if params["CalendarType"] == 1:
        if any(not params[name].is_integer() for name in DAY_PARAMETERS):
            raise ValueError("Calendar-day phenology requires whole days")
        params.update({name + "CD": int(params[name]) for name in DAY_PARAMETERS})
        params.update({name + "_CD": params[name] for name in ("CGC", "CDC")})
    return params, {"source": value["source"], "version": value["version"]}


def iso_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Expected an ISO date YYYY-MM-DD")
    return date.fromisoformat(value)


def weather_values(low, high, rain, et):
    low = scalar(low, -60, 65)
    return low, scalar(high, low, 65), scalar(rain, 0, 1000), scalar(et, .1, 30)


def weather_rows(weather):
    if isinstance(weather, dict) and "daily" in weather:
        record(weather, ("firstDate", "daily"))
        first = iso_day(weather["firstDate"])
        daily = weather["daily"]
        if not isinstance(daily, list) or not 1 <= len(daily) <= 730:
            raise ValueError("Expected 1 to 730 daily weather rows")
        rows = []
        for index, values in enumerate(daily):
            if not isinstance(values, list) or len(values) != 4:
                raise ValueError("Each day requires minC, maxC, rainMm and referenceEtMm")
            rows.append((*weather_values(*values), first + timedelta(days=index)))
        return rows
    record(weather, ("firstDate", "periods"))
    first = iso_day(weather["firstDate"])
    periods = weather["periods"]
    if not isinstance(periods, list) or not 1 <= len(periods) <= 730:
        raise ValueError("Expected 1 to 730 weather periods")
    rows = []
    for period in periods:
        record(period, ("days", "minC", "maxC", "rainMm", "referenceEtMm"))
        days = period["days"]
        if type(days) is not int or not 1 <= days <= 730 - len(rows):
            raise ValueError("Total weather coverage must be 1 to 730 days")
        values = weather_values(*(period[name] for name in ("minC", "maxC", "rainMm", "referenceEtMm")))
        offset = len(rows)
        rows.extend((*values, first + timedelta(days=offset + index)) for index in range(days))
    return rows


def run_job(_backend, _device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    result = simulate(job, Path.cwd())
    result["files"].insert(0, request.name)
    return result


def chloride_profile(field, config, schedule, salt_schedule, weather_rows, flux, storage, soil, output):
    step_name = "time_step_counter"
    layers = [(float(dz), float(fc)) for dz, fc in zip(soil.profile["dz"], soil.profile["th_fc"], strict=True)]
    depths = [dz for dz, _ in layers]
    columns = [f"th{index + 1}" for index in range(len(layers))]
    if (len(flux) != len(storage) or not flux[step_name].equals(storage[step_name]) or
            any(name not in storage for name in columns)):
        raise RuntimeError("AquaCrop chloride replay requires matching native water and soil-layer histories")
    initial_water = math.fsum(dz * fc * 1000 for dz, fc in layers)
    mass = initial_mass = initial_water * config["initialConcentrationMgL"] * 1e-6
    applied, precipitation, runoff_mass, drainage_mass, recharge = [], [], [], [], []
    concentration = config["initialConcentrationMgL"]
    peak = concentration
    threshold = config.get("reportAboveMgL")
    days_above = 0
    timeline = "crop-chloride-timeline.csv"
    with (output / timeline).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("date", "profileWaterMm", "appliedIrrigationMm", "rainMm", "runoffMm", "drainageMm",
                         "appliedChlorideKgM2", "rainChlorideKgM2", "runoffChlorideKgM2",
                         "drainageChlorideKgM2", "retainedChlorideKgM2", "profileChlorideMgL"))
        for index, (water, contents) in enumerate(zip(flux.to_dict("records"), storage.to_dict("records"), strict=True)):
            # AquaCrop may terminate at harvest and leave a zero-filled output tail.
            if index > 0 and all(value == 0 for value in water.values()) and all(value == 0 for value in contents.values()):
                continue
            if water[step_name] != index or index >= len(weather_rows) or len(recharge) != index:
                raise RuntimeError("AquaCrop water histories do not cover a contiguous requested weather calendar")
            _, _, rain, _, day = weather_rows[index]
            profile_water = math.fsum(float(contents[name]) * dz * 1000 for name, dz in zip(columns, depths, strict=True))
            irrigated, runoff, deep = (float(water[key]) for key in ("IrrDay", "Runoff", "DeepPerc"))
            drainage = deep + float(water.get("TileDrain", 0.))
            unsupported = [float(water.get(key, 0.)) for key in ("surface_storage", "CR", "GwIn")]
            if (not all(math.isfinite(value) for value in (profile_water, irrigated, runoff, drainage, *unsupported)) or
                    profile_water <= 0 or min(irrigated, runoff, drainage) < -1e-8 or any(abs(v) > 1e-7 for v in unsupported)):
                raise ValueError("Soil chloride requires finite water histories without ponded storage or groundwater inflow")
            scheduled = schedule.get(day, 0.)
            if irrigated > scheduled + 1e-7 or runoff > rain + irrigated + 1e-7:
                raise RuntimeError("Native field flux exceeds the supplied irrigation or surface water")
            irrigated, runoff, drainage = max(0., irrigated), max(0., runoff), max(0., drainage)
            irrigation_mass = salt_schedule.get(day, 0.) * min(1., irrigated / scheduled) if scheduled else 0.
            rain_mass = rain * config.get("rainChlorideMgL", 0.) * 1e-6
            incoming = irrigation_mass + rain_mass
            lost_surface = incoming * min(1., runoff / (rain + irrigated)) if rain + irrigated else 0.
            available = mass + incoming - lost_surface
            # A daily fully mixed bucket exports drainage at its end-of-day concentration.
            lost_bottom = available * drainage / (profile_water + drainage)
            mass = available - lost_bottom
            concentration = mass * 1e6 / profile_water
            peak = max(peak, concentration)
            days_above += threshold is not None and concentration > threshold
            applied.append(irrigation_mass)
            precipitation.append(rain_mass)
            runoff_mass.append(lost_surface)
            drainage_mass.append(lost_bottom)
            stamp = day.isoformat()
            recharge.append([stamp, drainage, lost_bottom])
            writer.writerow((stamp, profile_water, irrigated, rain, runoff, drainage,
                             irrigation_mass, rain_mass, lost_surface, lost_bottom, mass, concentration))
    applied_mass, rain_mass, lost_surface, lost_bottom = map(math.fsum, (applied, precipitation, runoff_mass, drainage_mass))
    residual = math.fsum((initial_mass, applied_mass, rain_mass, -lost_surface, -lost_bottom, -mass))
    if not math.isclose(residual, 0, abs_tol=1e-9 + 1e-10 * (initial_mass + applied_mass + rain_mass)):
        raise RuntimeError("Soil chloride mass did not balance")
    result = {"schema": "panai.soil-chloride.v1", "fieldId": field, "dayBoundary": "UTC",
              "profileDepthM": math.fsum(depths), "layerThicknessM": depths, "initialSoilChlorideKgM2": initial_mass,
              "finalSoilChlorideKgM2": mass, "appliedIrrigationChlorideKgM2": applied_mass,
              "unappliedIrrigationChlorideKgM2": max(0., math.fsum(salt_schedule.values()) - applied_mass),
              "precipitationChlorideKgM2": rain_mass, "runoffChlorideKgM2": lost_surface,
              "drainageChlorideKgM2": lost_bottom, "massResidualKgM2": residual,
              "peakProfileChlorideMgL": peak, "finalProfileChlorideMgL": concentration,
              "firstDate": recharge[0][0], "lastDate": recharge[-1][0], "drainageDaily": recharge}
    if threshold is not None:
        result.update(reportAboveMgL=threshold, daysAboveThreshold=days_above)
    report = "crop-chloride.json"
    (output / report).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
    return {key: value for key, value in result.items() if key != "drainageDaily"}, [timeline, report]


def simulate(job, output):
    import pandas as pd
    from aquacrop import AquaCropModel, Crop, FieldMngt, InitialWaterContent, IrrigationManagement, Soil
    from aquacrop.entities.crops.crop_params import crop_params

    job = record(job,
                 ("schemaVersion", "fieldId", "crop", "soil", "plantingDate", "weather"),
                 ("irrigation", "cropParameters", "paddy", "soilChloride"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected crop schemaVersion 1")
    field = job["fieldId"]
    if not isinstance(field, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", field):
        raise ValueError("Expected a stable field ID")
    species = resolve_species(job["crop"])
    if species["model"] not in ("aquacrop", "parameter-pack"):
        raise ValueError("This species requires a specialized model")
    if job["soil"] not in ("SandyLoam", "Loam", "ClayLoam"):
        raise ValueError("Expected a supported soil profile")
    preset = species.get("preset")
    parameters, provenance = {}, None
    if "cropParameters" in job:
        parameters, provenance = crop_parameters(job["cropParameters"])
        preset = f"panai-parameters-{species['id']}"
    elif not preset or preset not in crop_params:
        raise ValueError("This species has no supported AquaCrop preset; a compatible parameter pack is required")
    field_management = {}
    chloride = None
    if "soilChloride" in job:
        if "paddy" in job:
            raise ValueError("Ponded fields require a separate surface chloride balance")
        spec = record(job["soilChloride"], ("initialConcentrationMgL",), ("rainChlorideMgL", "reportAboveMgL"))
        chloride = {key: scalar(value, 0, 100000) for key, value in spec.items()}
    if "paddy" in job:
        if species["id"] != "rice":
            raise ValueError("Paddy bund settings require rice")
        paddy = record(job["paddy"], ("bundHeightM", "initialSurfaceWaterMm"))
        height = scalar(paddy["bundHeightM"], 0.01, 2)
        water = scalar(paddy["initialSurfaceWaterMm"], 0, height * 1000)
        field_management["field_management"] = FieldMngt(bunds=True, z_bund=height, bund_water=water)
    rows = weather_rows(job["weather"])
    start, end = rows[0][-1], rows[-1][-1]
    planting = iso_day(job["plantingDate"])
    if not start <= planting < end:
        raise ValueError("Planting must be inside the weather period")
    irrigation = job.get("irrigation", [])
    if not isinstance(irrigation, list) or len(irrigation) > len(rows):
        raise ValueError("Expected dated daily irrigation records")
    schedule, salt_schedule = {}, {}
    for entry in irrigation:
        record(entry, ("date", "depthMm", "chlorideKgM2") if chloride is not None else ("date", "depthMm"))
        day = iso_day(entry["date"])
        if day in schedule or not planting <= day <= end:
            raise ValueError("Irrigation dates must be unique and within the planted horizon")
        schedule[day] = scalar(entry["depthMm"], 0.01, 100)
        if chloride is not None:
            salt_schedule[day] = scalar(entry["chlorideKgM2"], 0, schedule[day] * .1)
    weather = pd.DataFrame(rows, columns=["MinTemp", "MaxTemp", "Precipitation", "ReferenceET", "Date"])
    weather["Date"] = pd.to_datetime(weather["Date"])
    weather.to_csv(output / "crop-weather.csv", index=False)
    if schedule:
        days = sorted(schedule)
        table = pd.DataFrame({"Date": pd.to_datetime(days), "Depth": [schedule[day] for day in days]})
        management = IrrigationManagement(3, Schedule=table, MaxIrr=max(schedule.values()),
                                          MaxIrrSeason=sum(schedule.values()))
    else:
        management = IrrigationManagement(0)
    if provenance:
        # AquaCrop also constructs its fallow copy by name. Register the complete
        # profile for both constructions inside this job's isolated interpreter.
        crop_params[preset] = {"Name": preset, **parameters}
    soil = Soil(job["soil"])
    try:
        model = AquaCropModel(sim_start_time=start.strftime("%Y/%m/%d"),
                              sim_end_time=end.strftime("%Y/%m/%d"), weather_df=weather,
                              soil=soil, crop=Crop(preset, planting_date=planting.strftime("%m/%d")),
                              initial_water_content=InitialWaterContent(value=["FC"]),
                              irrigation_management=management, **field_management)
        model.run_model(till_termination=True)
    finally:
        if provenance:
            crop_params.pop(preset, None)
    flux, growth, harvest = model.get_water_flux(), model.get_crop_growth(), model.get_simulation_results()
    if flux.empty or growth.empty:
        raise RuntimeError("AquaCrop returned no daily outputs")
    flux.to_csv(output / "crop-water-flux.csv", index=False)
    growth.to_csv(output / "crop-growth.csv", index=False)
    storage = model.get_water_storage()
    storage.to_csv(output / "crop-water-storage.csv", index=False)
    harvest.to_csv(output / "crop-seasons.csv", index=False)
    seasons = []
    for _, entry in harvest.iterrows():
        stamp = entry["Harvest Date (YYYY/MM/DD)"]
        value = entry["Dry yield (tonne/ha)"]
        if pd.isna(stamp) or pd.isna(value):
            continue
        harvested = pd.Timestamp(stamp).date()
        if start <= harvested <= end:
            yield_value = float(value)
            if not math.isfinite(yield_value) or yield_value < 0:
                raise RuntimeError("AquaCrop returned an invalid dry yield")
            seasons.append({"date": harvested.isoformat(), "dryYieldTonnesPerHa": yield_value})
    (output / "crop-harvest.json").write_text(json.dumps({"schema": "panai.crop-harvest.v1", "fieldId": field,
                                                    "seasons": seasons}, allow_nan=False) + "\n", encoding="utf-8")
    extra, extra_files = {}, []
    if chloride is not None:
        chloride_report, extra_files = chloride_profile(field, chloride, schedule, salt_schedule, rows, flux, storage, soil, output)
        extra["soilChloride"] = chloride_report
    return {"schemaVersion": 1, "fieldId": field, "crop": job["crop"], "soil": job["soil"],
            "speciesId": species["id"], "parameterMode": "provided" if provenance else "native",
            "nativePreset": None if provenance else preset, "parameterProvenance": provenance,
            "weatherDays": len(rows), "firstDate": start.isoformat(), "lastDate": end.isoformat(),
            "scheduleMm": sum(schedule.values()), "appliedIrrigationMm": math.fsum(flux["IrrDay"]),
            "waterFluxRows": len(flux), "seasonRows": len(harvest), "harvests": seasons, **extra,
            "files": ["crop-weather.csv", "crop-water-flux.csv", "crop-growth.csv",
                      "crop-water-storage.csv", "crop-seasons.csv", "crop-harvest.json", *extra_files]}

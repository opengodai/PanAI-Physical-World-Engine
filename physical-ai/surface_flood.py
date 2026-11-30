"""Conservative 2D surface routing for friction-dominated water spreading."""

import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


helpers = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
record, scalar, unique_object, identifier = (helpers[key] for key in ("record", "scalar", "unique_object", "identifier"))


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected integer in [{low}, {high}]")
    return value


def field(rows, count, width, lower, upper):
    if not isinstance(rows, list) or len(rows) != count or any(not isinstance(row, list) or len(row) != width for row in rows):
        raise ValueError("Surface fields must match the rectangular grid")
    return [scalar(value, lower, upper) for row in rows for value in row]


def locations(items, rows, cols, reference, cell_size, extra=(), optional=()):
    fields = ("eastingM", "northingM") if reference is not None else ("row", "column")
    objects = helpers["collection"](items, (1, 24), (*fields, *extra), optional)
    if reference is None:
        return {name: integer(spec["row"], 0, rows - 1) * cols + integer(spec["column"], 0, cols - 1)
                for name, spec in objects.items()}
    indices = {}
    for name, spec in objects.items():
        x, y = scalar(spec["eastingM"], -1e8, 1e8), scalar(spec["northingM"], -1e8, 1e8)
        col = math.floor((x - reference["westM"]) / cell_size)
        row = math.floor((reference["northM"] - y) / cell_size)
        if not 0 <= col < cols or not 0 <= row < rows:
            raise ValueError(f"Projected location {name} is outside the DEM window")
        indices[name] = row * cols + col
    return indices


def outlets_for(job, ny, nx, reference, spacing, count):
    if "outlets" not in job:
        return []
    items = job["outlets"]
    fields = ("side", "crestDepthM", "widthM", "flowCoefficient")
    cells = locations(items, ny, nx, reference, spacing, fields, ("tailwaterStageM", "allowReverse"))
    resolved, seen = [], set()
    for item in items:
        name, side = item["id"], item["side"]
        cell = cells[name]
        row, col = divmod(cell, nx)
        edges = {"north": row == 0, "south": row == ny - 1, "west": col == 0, "east": col == nx - 1}
        if not isinstance(side, str) or not edges.get(side) or (cell, side) in seen:
            raise ValueError("Each outlet must occupy a distinct exterior grid face")
        seen.add((cell, side))
        crest = scalar(item["crestDepthM"], 0, 100)
        width = scalar(item["widthM"], .01, spacing)
        coefficient = scalar(item["flowCoefficient"], .001, 10)
        series = item.get("tailwaterStageM")
        reverse = item.get("allowReverse", True)
        if type(reverse) is not bool:
            raise ValueError("Outlet allowReverse must be a boolean")
        if "tailwaterStageM" in item:
            if not isinstance(series, list) or len(series) != count:
                raise ValueError("Outlet tailwater stages must cover all surface intervals")
            series = [scalar(stage, -1000, 9100) for stage in series]
        resolved.append((name, cell, crest, width * coefficient, series, reverse))
    return resolved


def weir_exchange(inside, outside, coefficient):
    high, low = max(inside, outside), min(inside, outside)
    if high == low:
        return 0.
    reduction = (1. - (low / high)**1.5)**.385
    return math.copysign(coefficient * high**1.5 * reduction, inside - outside)


def advance(bed, volume, faces, area, spacing, roughness, dt, rates, outlets, infiltration):
    depths = [water / area for water in volume]
    heads = [ground + depth for ground, depth in zip(bed, depths, strict=True)]
    slope_scale = 1 / spacing
    mobility = [0.] * len(bed)
    outgoing = [0.] * len(bed)
    flows = []
    for a, b in faces:
        hi, lo = (a, b) if heads[a] >= heads[b] else (b, a)
        jump = heads[hi] - heads[lo]
        wet = max(0., heads[hi] - max(bed[hi], bed[lo]))
        if not wet or not jump:
            continue
        # A regularized slope near horizontal keeps the explicit diffusion step bounded.
        conductance = wet**(5 / 3) / (roughness * math.sqrt(max(jump * slope_scale, 1e-5)))
        rate = conductance * jump
        mobility[hi] += conductance
        mobility[lo] += conductance
        outgoing[hi] += rate
        flows.append((hi, lo, rate))
    outflow = []
    for name, cell, crest, coefficient, exterior, reverse in outlets:
        inside = max(0., depths[cell] - crest)
        outside = max(0., exterior - (bed[cell] + crest)) if exterior is not None else 0.
        rate = weir_exchange(inside, outside, coefficient)
        if rate and (rate > 0 or reverse):
            outflow.append((name, cell, rate))
            outgoing[cell] += max(0., rate)
            # Bound this explicit exchange by its secant so a substep cannot overshoot equal heads.
            mobility[cell] += abs(rate / (inside - outside))
    active = max(mobility)
    if active:
        dt = min(dt, .4 * area / active)
    for water, flow in zip(volume, outgoing, strict=True):
        if flow:
            dt = min(dt, .8 * water / flow)
    for a, b, rate in flows:
        moved = rate * dt
        volume[a] -= moved
        volume[b] += moved
    released = {}
    for name, cell, rate in outflow:
        moved = rate * dt
        volume[cell] -= moved
        released[name] = moved
    for index, rate in rates:
        volume[index] += rate * dt
    infiltrated = 0.
    for index, rate in infiltration:
        depth_loss = min(max(0., volume[index]), rate * dt)
        volume[index] -= depth_loss
        infiltrated += depth_loss
    return dt, released, infiltrated


def grid_faces(ny, nx):
    faces = [(i, i + 1) for i in range(ny * nx) if i % nx < nx - 1]
    faces += [(i, i + nx) for i in range((ny - 1) * nx)]
    return faces


def terrain_grid(spec):
    reference = None
    terrain = spec
    if "demGrid" in spec:
        if {"terrainM", "cellSizeM"}.intersection(spec):
            raise ValueError("Provide either a DEM grid or a manual terrain")
        terrain = record(spec["demGrid"], ("terrainM", "cellSizeM", "spatialReference"), ("geographicCorners",))
        reference = record(terrain["spatialReference"], ("crs", "westM", "northM", "verticalDatum", "sourceSha256"))
        if not isinstance(spec.get("locationCrs"), str) or spec["locationCrs"] != reference["crs"]:
            raise ValueError("Surface locations must use the DEM's projected CRS")
        for key in ("westM", "northM"):
            scalar(reference[key], -1e8, 1e8)
    elif "locationCrs" in spec:
        raise ValueError("A projected location CRS requires a DEM grid")
    rows = terrain.get("terrainM")
    if not isinstance(rows, list) or not 2 <= len(rows) <= 24 or not isinstance(rows[0], list):
        raise ValueError("Surface requires a grid of 2 to 24 rows and columns")
    ny, nx = len(rows), integer(len(rows[0]), 2, 24)
    return (ny, nx, field(rows, ny, nx, -1000, 9000), scalar(terrain.get("cellSizeM"), .5, 1000),
            reference, terrain.get("geographicCorners"))


def infiltration_for(spec, ny, nx, area):
    if "infiltrationMmHour" not in spec:
        return []
    return [(i, value * area / 3600000) for i, value in enumerate(
        field(spec["infiltrationMmHour"], ny, nx, 0, 5000)) if value]


def active_outlets(outlets, index):
    return [(name, cell, crest, coefficient, stages[index] if stages is not None else None, reverse)
            for name, cell, crest, coefficient, stages, reverse in outlets]


def pump_curve(values):
    if not isinstance(values, list) or not 2 <= len(values) <= 16:
        raise ValueError("Use 2 to 16 head/flow pump curve points")
    points = []
    for item in values:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError("Pump curve points need head in metres and flow in cubic metres per second")
        points.append((scalar(item[0], 0, 1000), scalar(item[1], 0, 100)))
    if (points[0][1] <= 0 or points[-1][1] != 0 or
            any(a[0] >= b[0] or a[1] < b[1] for a, b in zip(points, points[1:]))):
        raise ValueError("Pump curve needs strictly increasing heads, nonincreasing flow and zero shutoff flow")
    return points


def pump_flow(curve, head):
    if head <= curve[0][0]:
        return curve[0][1]
    for left, right in zip(curve, curve[1:]):
        if head < right[0]:
            return left[1] + (head - left[0]) / (right[0] - left[0]) * (right[1] - left[1])
    return 0.


class SurfacePumps:
    def __init__(self, spec, limits, ny, nx, reference, cell_size, sample, count):
        record(spec, ("startAt", "pumps"), ("reservationFloorW",))
        self.start_at = spec["startAt"]
        if not isinstance(self.start_at, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", self.start_at):
            raise ValueError("Pumping clock needs a whole-second UTC start")
        datetime.fromisoformat(self.start_at) + timedelta(seconds=count * sample)
        self.floor = scalar(spec.get("reservationFloorW", 0), 0, 1e9)
        fields = ("dischargeStageM", "additionalHeadM", "minimumIntakeDepthM", "efficiency", "headFlowCurve")
        cells = locations(spec["pumps"], ny, nx, reference, cell_size, fields)
        if len(set(cells.values())) != len(cells):
            raise ValueError("Pumps must use distinct intake cells")
        self.units = []
        for item in spec["pumps"]:
            name = item["id"]
            self.units.append((name, cells[name], scalar(item["dischargeStageM"], -1000, 9000),
                               scalar(item["additionalHeadM"], .001, 1000),
                               scalar(item["minimumIntakeDepthM"], 0, 100), scalar(item["efficiency"], .01, 1),
                               pump_curve(item["headFlowCurve"])))
        if limits is None:
            self.limits = [math.inf] * count
        else:
            if not isinstance(limits, list) or len(limits) != count:
                raise ValueError("Surface pump power allocation must cover each interval")
            self.limits = [scalar(value, 0, 1e9) for value in limits]
        self.limited = limits is not None
        self.sample = sample
        self.used_joules, self.request_joules, self.peaks = ([0.] * count for _ in range(3))
        self.volumes = {name: 0. for name in cells}
        self.bin_volumes = [0.] * count

    def draw(self, volume, bed, area, dt, bucket):
        working = []
        for name, cell, discharge, losses, minimum, efficiency, curve in self.units:
            depth = volume[cell] / area
            if depth <= minimum:
                continue
            head = max(0., discharge - bed[cell] - depth) + losses
            flow = min(pump_flow(curve, head), (volume[cell] - minimum * area) / dt)
            if flow > 0:
                working.append((name, cell, flow, 9806.65 * flow * head / efficiency))
        demand = math.fsum(watts for _, _, _, watts in working)
        if demand > 1e9:
            raise ValueError("Surface pump power exceeds the grid contract")
        supplied = min(demand, self.limits[bucket])
        ratio = supplied / demand if demand else 0.
        self.peaks[bucket] = max(self.peaks[bucket], supplied)
        self.request_joules[bucket] += demand * dt
        self.used_joules[bucket] += supplied * dt
        removed = 0.
        for name, cell, flow, _ in working:
            amount = flow * ratio * dt
            volume[cell] -= amount
            self.volumes[name] += amount
            removed += amount
        self.bin_volumes[bucket] += removed

    def write(self, surface, source_kind="surface-pump"):
        sample = self.sample
        files = []
        traces = [("surface-pump-load.json", source_kind + "s", [value / sample for value in self.used_joules])]
        if not self.limited:
            traces.append(("surface-pump-reservation.json", source_kind + "-reservation",
                           [max(value, self.floor) for value in self.peaks]))
        for filename, kind, watts in traces:
            result = {"schema": "panai.electrical-load.v1", "sourceKind": kind, "sourceId": surface,
                      "startAt": self.start_at, "horizonSeconds": len(watts) * sample,
                      "energyWh": math.fsum(watts) * sample / 3600,
                      "intervals": [[i * sample, sample, value] for i, value in enumerate(watts)]}
            Path(filename).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
            files.append(filename)
        with Path("surface-pump-timeline.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("startSeconds", "durationSeconds", "pumpedM3", "meanRequestedW", "meanUsedW", "peakUsedW"))
            writer.writerows((i * sample, sample, volume, demand / sample, used / sample, peak)
                             for i, (volume, demand, used, peak) in enumerate(zip(
                                 self.bin_volumes, self.request_joules, self.used_joules, self.peaks, strict=True)))
        files.append("surface-pump-timeline.csv")
        return {"pumpedM3": math.fsum(self.volumes.values()), "byPumpM3": self.volumes,
                "requestedWh": math.fsum(self.request_joules) / 3600, "usedWh": math.fsum(self.used_joules) / 3600,
                "peakUsedW": max(self.peaks), "gridLimited": self.limited}, files


def write_grid(filename, nx, bed, peaks, volume, area, spacing, reference):
    with Path(filename).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        extra = ("eastingM", "northingM") if reference else ()
        writer.writerow(("row", "column", "terrainM", "peakDepthM", "finalDepthM", *extra))
        for i, (peak, water) in enumerate(zip(peaks, volume, strict=True)):
            row, col = divmod(i, nx)
            coordinates = ((reference["westM"] + (col + .5) * spacing, reference["northM"] - (row + .5) * spacing)
                           if reference else ())
            writer.writerow((row, col, bed[i], peak, water / area, *coordinates))


class SurfaceExchange:
    """A shared-volume exchange layer advanced on each native drainage tick."""

    def __init__(self, spec, elevations, dt, sample, count, pump_limits=None):
        record(spec, ("manningN", "links", "monitors"), ("initialDepthM", "exchangeMode", "terrainM", "cellSizeM",
            "demGrid", "locationCrs", "verticalDatum", "outlets", "infiltrationMmHour", "pumping"))
        self.ny, self.nx, self.bed, self.spacing, self.reference, self.corners = terrain_grid(spec)
        if self.reference and spec.get("verticalDatum") != self.reference["verticalDatum"]:
            raise ValueError("Coupled drainage elevations must declare the DEM's vertical datum")
        self.area = self.spacing**2
        self.roughness = scalar(spec["manningN"], .008, .3)
        self.dt = dt
        self.faces = grid_faces(self.ny, self.nx)
        self.volume = ([v * self.area for v in field(spec["initialDepthM"], self.ny, self.nx, 0, 100)]
                       if "initialDepthM" in spec else [0.] * len(self.bed))
        self.initial = math.fsum(self.volume)
        self.peaks = [v / self.area for v in self.volume]
        self.received = 0.
        self.captured = 0.
        self.steps = 0
        self.sample = sample
        self.outlets = outlets_for(spec, self.ny, self.nx, self.reference, self.spacing, count)
        self.infiltration = infiltration_for(spec, self.ny, self.nx, self.area)
        if pump_limits is not None and "pumping" not in spec:
            raise ValueError("Coupled surface pump limits require a pumping configuration")
        self.pumps = (SurfacePumps(spec["pumping"], pump_limits, self.ny, self.nx, self.reference,
                                  self.spacing, sample, count) if "pumping" in spec else None)
        self.outgoing = {item[0]: 0. for item in self.outlets}
        self.incoming = dict.fromkeys(self.outgoing, 0.)
        self.infiltrated = 0.
        self.budget = []
        self.previous_totals = (0., 0., 0., 0., 0., 0.)
        self.previous_storage = self.initial
        self.grouped = {}
        cells = locations(spec["links"], self.ny, self.nx, self.reference, self.spacing,
                          ("widthM", "flowCoefficient", "maxCaptureM3S"))
        if len(set(cells.values())) != len(cells) or cells.keys() != elevations.keys():
            raise ValueError("Each unponded SWMM junction needs a distinct mapped surface cell")
        for link in spec["links"]:
            name = link["id"]
            cell = cells[name]
            if not math.isclose(self.bed[cell], elevations[name], rel_tol=0, abs_tol=.001):
                raise ValueError("Mapped cell and SWMM junction rim must share the same elevation datum")
            coefficient = scalar(link["widthM"], .01, self.spacing) * scalar(link["flowCoefficient"], .001, 10)
            self.grouped[name] = (cell, coefficient, scalar(link["maxCaptureM3S"], 0, 100))
        self.monitors = locations(spec["monitors"], self.ny, self.nx, self.reference, self.spacing)

    def water_stage(self, name):
        cell, _, _ = self.grouped[name]
        return self.bed[cell] + self.volume[cell] / self.area

    def capture(self, heads, overflowing):
        transfers = {}
        for name, (cell, coefficient, maximum) in self.grouped.items():
            surface = self.volume[cell] / self.area
            pipe = max(0., heads[name] - self.bed[cell])
            rate = max(0., weir_exchange(surface, pipe, coefficient)) if not overflowing[name] else 0.
            rate = min(rate, maximum, self.volume[cell] / self.dt)
            # Below this floor EPA SWMM rounds an external lateral inflow down to zero.
            if rate < 1e-6:
                rate = 0.
            moved = rate * self.dt
            self.volume[cell] -= moved
            self.captured += moved
            transfers[name] = (rate, surface)
        return transfers

    def route(self, overflow, bucket):
        rates = [(cell, overflow[name]) for name, (cell, _, _) in self.grouped.items()]
        self.received += math.fsum(overflow.values()) * self.dt
        boundaries = active_outlets(self.outlets, bucket)
        elapsed = 0.
        while elapsed < self.dt - 1e-10:
            remaining = self.dt - elapsed
            dt, released, infiltrated = advance(self.bed, self.volume, self.faces, self.area, self.spacing, self.roughness,
                                                  remaining, rates, boundaries, self.infiltration)
            self.steps += 1
            if dt < min(1e-7, remaining) or self.steps * len(self.bed) > 8_000_000 or min(self.volume) < -1e-9:
                raise ValueError("Coupled surface exceeded its stable integration budget")
            elapsed += dt
            self.infiltrated += infiltrated
            for name, value in released.items():
                self.outgoing[name] += max(value, 0.)
                self.incoming[name] += max(-value, 0.)
            if self.pumps:
                self.pumps.draw(self.volume, self.bed, self.area, dt, bucket)
            self.peaks = [max(peak, v / self.area) for peak, v in zip(self.peaks, self.volume, strict=True)]

    def record_budget(self, bucket):
        totals = (self.received, self.captured, math.fsum(self.incoming.values()),
                  math.fsum(self.outgoing.values()), self.infiltrated,
                  math.fsum(self.pumps.volumes.values()) if self.pumps else 0.)
        exchange = tuple(now - prev for now, prev in zip(totals, self.previous_totals, strict=True))
        stored = math.fsum(self.volume)
        received, captured, boundary_in, boundary_out, infiltrated, pumped = exchange
        residual = self.previous_storage + received - captured + boundary_in - boundary_out - infiltrated - pumped - stored
        self.budget.append((bucket * self.sample, self.sample, self.previous_storage, *exchange, stored, residual))
        self.previous_totals, self.previous_storage = totals, stored

    def write(self):
        retained = math.fsum(self.volume)
        incoming, outgoing = math.fsum(self.incoming.values()), math.fsum(self.outgoing.values())
        pumped = math.fsum(self.pumps.volumes.values()) if self.pumps else 0.
        residual = self.initial + self.received - self.captured + incoming - outgoing - self.infiltrated - pumped - retained
        if not math.isclose(residual, 0., rel_tol=0, abs_tol=1e-7):
            raise ValueError("Coupled surface water balance did not close")
        write_grid("coupled-surface-grid.csv", self.nx, self.bed, self.peaks, self.volume, self.area, self.spacing, self.reference)
        with Path("coupled-surface-budget.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("startSeconds", "durationSeconds", "initialM3", "fromSWMMM3", "toSWMMM3",
                             "boundaryInflowM3", "outletVolumeM3", "infiltratedM3", "pumpedM3", "retainedM3", "residualM3"))
            writer.writerows(self.budget)
        if self.corners is not None:
            write_geographic_grid(self.corners, self.ny, self.nx, self.peaks, self.volume, self.area)
        return {"initialM3": self.initial, "fromSWMMM3": self.received, "toSWMMM3": self.captured,
                "boundaryInflowM3": incoming, "outletVolumeM3": outgoing, "infiltratedM3": self.infiltrated,
                "pumpedM3": pumped,
                "boundaryInflowsM3": self.incoming, "outletsM3": self.outgoing,
                "finalM3": retained, "balanceResidualM3": residual,
                **({"spatialReference": self.reference} if self.reference else {})}


def write_geographic_grid(corners, ny, nx, peaks, volume, area):
    if (not isinstance(corners, list) or len(corners) != ny + 1 or
            any(not isinstance(row, list) or len(row) != nx + 1 for row in corners)):
        raise ValueError("Geographic corners must cover the complete surface grid")
    vertices = []
    for row in corners:
        line = []
        for point in row:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("Surface corner requires WGS84 longitude and latitude")
            line.append([scalar(point[0], -180, 180), scalar(point[1], -90, 90)])
        vertices.append(line)
    features = []
    for index, peak in enumerate(peaks):
        row, col = divmod(index, nx)
        ring = [vertices[row + 1][col], vertices[row + 1][col + 1], vertices[row][col + 1], vertices[row][col]]
        if max(point[0] for point in ring) - min(point[0] for point in ring) > 180:
            raise ValueError("Surface flood export requires cells within one side of the antimeridian")
        features.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[*ring, ring[0]]]},
                         "properties": {"row": row, "column": col, "peakDepthM": peak,
                                        "finalDepthM": volume[index] / area}})
    Path("surface-flood-map.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features},
                                                            allow_nan=False), encoding="utf-8")


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "surfaceId", "manningN", "sampleSeconds", "steps", "inlets", "monitors", "inflowsM3"),
                 ("initialDepthM", "cellSizeM", "terrainM", "demGrid", "locationCrs", "outlets", "infiltrationMmHour",
                  "pumping", "pumpGridW"))
    integer(job["schemaVersion"], 1, 1)
    surface = identifier(job["surfaceId"])
    ny, nx, bed, spacing, reference, corners = terrain_grid(job)
    area = spacing * spacing
    roughness = scalar(job["manningN"], .008, .3)
    sample = integer(job["sampleSeconds"], 5, 60)
    count = integer(job["steps"], 1, min(960, 4800 // sample))
    inlets = locations(job["inlets"], ny, nx, reference, spacing)
    monitors = locations(job["monitors"], ny, nx, reference, spacing)
    outlets = outlets_for(job, ny, nx, reference, spacing, count)
    infiltration = infiltration_for(job, ny, nx, area)
    if "pumpGridW" in job and "pumping" not in job:
        raise ValueError("Surface pump power allocation requires a pump configuration")
    pumps = (SurfacePumps(job["pumping"], job.get("pumpGridW"), ny, nx, reference, spacing, sample, count)
             if "pumping" in job else None)
    provided = record(job["inflowsM3"], inlets)
    for values in provided.values():
        if not isinstance(values, list) or len(values) != count:
            raise ValueError("Surface source volumes must cover every interval")
    supplied = {key: [scalar(value, 0, 1e6) for value in values] for key, values in provided.items()}
    volume = ([depth * area for depth in field(job["initialDepthM"], ny, nx, 0, 100)] if "initialDepthM" in job
              else [0.] * len(bed))
    initial = math.fsum(volume)
    faces = grid_faces(ny, nx)
    bins = {key: [] for key in monitors}
    peaks, microsteps = [value / area for value in volume], 0
    outgoing, infiltration_total, budget = {item[0]: 0. for item in outlets}, 0., []
    incoming = dict.fromkeys(outgoing, 0.)
    for index in range(count):
        rates = [(cell, supplied[name][index] / sample) for name, cell in inlets.items()]
        boundaries = active_outlets(outlets, index)
        bucket = {name: volume[cell] / area for name, cell in monitors.items()}
        start_volume = math.fsum(volume)
        outlet_bin, inlet_bin, infiltration_bin = dict.fromkeys(outgoing, 0.), dict.fromkeys(incoming, 0.), 0.
        elapsed = 0.
        while elapsed < sample - 1e-10:
            remaining_time = sample - elapsed
            dt, released, infiltrated = advance(bed, volume, faces, area, spacing, roughness,
                                                 min(1., remaining_time), rates, boundaries, infiltration)
            microsteps += 1
            if dt < min(1e-7, remaining_time) or microsteps * len(bed) > 8_000_000 or min(volume) < -1e-9:
                raise ValueError("Surface routing exceeded its stable integration budget")
            elapsed += dt
            for name, value in released.items():
                outlet_bin[name] += max(value, 0.)
                inlet_bin[name] += max(-value, 0.)
            infiltration_bin += infiltrated
            if pumps:
                pumps.draw(volume, bed, area, dt, index)
            for name, cell in monitors.items():
                bucket[name] = max(bucket[name], volume[cell] / area)
            peaks = [max(peak, water / area) for peak, water in zip(peaks, volume, strict=True)]
        for name in monitors:
            bins[name].append(bucket[name])
        for name, value in outlet_bin.items():
            outgoing[name] += value
            incoming[name] += inlet_bin[name]
        infiltration_total += infiltration_bin
        incoming_bin = math.fsum(rate * sample for _, rate in rates)
        end_volume = math.fsum(volume)
        drained_bin = math.fsum(outlet_bin.values())
        reverse_bin = math.fsum(inlet_bin.values())
        pumped_bin = pumps.bin_volumes[index] if pumps else 0.
        budget.append((index * sample, sample, start_volume, incoming_bin, drained_bin, infiltration_bin, end_volume,
                       start_volume + incoming_bin + reverse_bin - drained_bin - infiltration_bin - pumped_bin - end_volume,
                       reverse_bin, pumped_bin, *outlet_bin.values(), *inlet_bin.values()))
    injected = math.fsum(value for values in supplied.values() for value in values)
    remaining = math.fsum(volume)
    outlet_total = math.fsum(outgoing.values())
    boundary_inflow = math.fsum(incoming.values())
    pumped_total = math.fsum(pumps.volumes.values()) if pumps else 0.
    accounted = remaining + outlet_total + infiltration_total + pumped_total
    total_water = initial + injected + boundary_inflow
    if not math.isclose(total_water, accounted, abs_tol=1e-7, rel_tol=1e-9):
        raise ValueError("Surface water volume did not close")
    write_grid("surface-flood-grid.csv", nx, bed, peaks, volume, area, spacing, reference)
    state = {"schema": "panai.stormwater-ponding.v1", "networkId": surface, "sampleSeconds": sample,
             "horizonSeconds": sample * count, "peakPondedM": bins}
    Path("surface-flood-depths.json").write_text(json.dumps(state, allow_nan=False), encoding="utf-8")
    summary = {"schema": "panai.surface-flood-result.v1", "surfaceId": surface, "rows": ny, "columns": nx,
               "cellSizeM": spacing, "maximumDepthM": max(peaks), "initialM3": initial, "injectedM3": injected,
               "retainedM3": remaining, "outletVolumeM3": outlet_total, "outletsM3": outgoing,
               "boundaryInflowM3": boundary_inflow, "boundaryInflowsM3": incoming,
               "infiltratedM3": infiltration_total, "balanceResidualM3": total_water - accounted,
               "internalSteps": microsteps}
    if reference:
        summary["spatialReference"] = reference
    files = [request.name, "surface-flood-grid.csv", "surface-flood-depths.json", "surface-flood-summary.json"]
    if pumps:
        summary["pumping"], pump_files = pumps.write(surface)
        files.extend(pump_files)
    with Path("surface-flood-water-budget.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startSeconds", "durationSeconds", "initialM3", "incomingM3", "outletM3", "infiltratedM3",
                         "retainedM3", "residualM3", "boundaryInflowM3", "pumpedM3",
                         *("outlet_" + name + "_M3" for name in outgoing),
                         *("backflow_" + name + "_M3" for name in incoming)))
        writer.writerows(budget)
    files.append("surface-flood-water-budget.csv")
    if corners is not None:
        write_geographic_grid(corners, ny, nx, peaks, volume, area)
        files.append("surface-flood-map.geojson")
    Path("surface-flood-summary.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}

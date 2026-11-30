"""Discrete-event resource and process model shared by industry workflows."""
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import runpy

_validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_sumo.py")))
record = _validation["record"]
integer = _validation["integer"]
scalar = _validation["scalar"]
identified = _validation["identified"]
unique_object = _validation["unique_object"]
seconds_to_milliseconds = _validation["seconds_to_milliseconds"]
MILLISECONDS_PER_SECOND = 1000


def seconds(ticks):
    whole, fraction = divmod(ticks, MILLISECONDS_PER_SECOND)
    return whole if not fraction else ticks / MILLISECONDS_PER_SECOND


class TideAdmission:
    def __init__(self, spec, horizon, stations, wave=None):
        record(spec, ("datum", "stationId", "chartedDepthM", "underKeelClearanceM", "maneuverSeconds",
                      "samples", "maxCurvatureMPerS2"))
        self.station, self.datum = spec["stationId"], spec["datum"]
        if (not isinstance(self.station, str) or self.station not in stations or
                not isinstance(self.datum, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.datum)):
            raise ValueError("Tide gate requires a known station and chart datum")
        self.maneuver = integer(spec["maneuverSeconds"], 1, horizon // 1000) * 1000
        self.charted = scalar(spec["chartedDepthM"], 0, 1000)
        self.clearance = scalar(spec["underKeelClearanceM"], 0, 50)
        curvature = scalar(spec["maxCurvatureMPerS2"], 0, 1000)
        raw = spec["samples"]
        if not isinstance(raw, list) or not 2 <= len(raw) <= 1025:
            raise ValueError("Tide gate requires a bounded water-level series")
        samples = []
        for row in raw:
            if not isinstance(row, list) or len(row) != 2:
                raise ValueError("Tide samples require elapsed milliseconds and level in metres")
            t = integer(row[0], 0, 604800000)
            if (not samples and t != 0) or (samples and t <= samples[-1][0]):
                raise ValueError("Tide samples must increase from zero")
            samples.append((t, scalar(row[1], -2000, 2000)))
        if samples[-1][0] < horizon:
            raise ValueError("Tide gate requires water levels through the full port horizon")
        self.segments = [(a, b, first, last, curvature * ((b - a) / 1000)**2 / 8)
                         for (a, first), (b, last) in zip(samples, samples[1:]) if a < horizon]
        self.horizon = horizon
        self.windows = {}
        self.wave = wave
        self.wave_segments = []
        self.wave_windows = []
        if wave is not None:
            record(wave, ("stationId", "datum", "transectId", "maximumRegularWaveHeightM", "samples"))
            if wave["stationId"] != self.station or wave["datum"] != self.datum:
                raise ValueError("Tide and wave constraints require the same berth and vertical datum")
            self.wave_limit = scalar(wave["maximumRegularWaveHeightM"], 0, 20)
            raw_heights = wave["samples"]
            if not isinstance(raw_heights, list) or len(raw_heights) != len(samples):
                raise ValueError("Coastal wave samples must use the tide clock")
            heights = []
            for pair, (instant, _) in zip(raw_heights, samples, strict=True):
                if not isinstance(pair, list) or len(pair) != 2 or type(pair[0]) is not int or pair[0] != instant:
                    raise ValueError("Coastal wave samples must use the tide clock")
                heights.append(None if pair[1] is None else scalar(pair[1], 0, 200))
            for i in range(len(heights) - 1):
                a, b = samples[i][0], min(samples[i + 1][0], horizon)
                if a >= b or heights[i] is None or heights[i + 1] is None:
                    continue
                peak = max(heights[i], heights[i + 1])
                if peak <= self.wave_limit:
                    self.wave_segments.append((a, b, peak))
                    if self.wave_windows and a == self.wave_windows[-1][1]:
                        self.wave_windows[-1] = (self.wave_windows[-1][0], b)
                    else:
                        self.wave_windows.append((a, b))

    def build_windows(self, draft):
        required = draft + self.clearance
        windows = []
        for a, b, first, last, error in self.segments:
            low = self.charted + first - error - required - 1e-9
            high = self.charted + last - error - required - 1e-9
            if low < 0 and high < 0:
                continue
            start, end = a, b
            if low < 0:
                start = math.ceil(a + (b - a) * (-low) / (high - low))
            elif high < 0:
                end = math.floor(a + (b - a) * low / (low - high))
            end = min(end, self.horizon)
            if start > end:
                continue
            if windows and start <= windows[-1][1]:
                windows[-1] = (windows[-1][0], max(windows[-1][1], end))
            else:
                windows.append((start, end))
        if self.wave is None:
            return windows
        combined = []
        i = j = 0
        while i < len(windows) and j < len(self.wave_windows):
            depth_start, depth_end = windows[i]
            wave_start, wave_end = self.wave_windows[j]
            first, last = max(depth_start, wave_start), min(depth_end, wave_end)
            if first < last:
                combined.append((first, last))
            if depth_end <= wave_end:
                i += 1
            if wave_end <= depth_end:
                j += 1
        return combined

    def next_start(self, draft, now):
        if draft not in self.windows:
            self.windows[draft] = self.build_windows(draft)
        for first, last in self.windows[draft]:
            start = max(first, now)
            if start + self.maneuver <= last:
                return start, last - self.maneuver
        return None, None

    def minimum_depth(self, start):
        end = start + self.maneuver
        depths = []
        for a, b, first, last, error in self.segments:
            left, right = max(start, a), min(end, b)
            if left >= right:
                continue
            slope = (last - first) / (b - a)
            depth = self.charted + first - error + slope * ((left if slope >= 0 else right) - a)
            depths.append(depth)
        return min(depths)

    def maneuver_wave_height(self, start):
        return max(peak for a, b, peak in self.wave_segments if a < start + self.maneuver and b > start)


def garment_revision_metadata(value):
    record(value, ("garmentId", "baselineRevision", "candidateRevision", "policyId", "policySha256",
                   "conditionsSha256", "verdict", "inspectionEvidence"))
    ids = [value[key] for key in ("garmentId", "baselineRevision", "candidateRevision", "policyId")]
    if (any(not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", item) for item in ids) or
            value["baselineRevision"] == value["candidateRevision"] or value["verdict"] not in ("pass", "fail")):
        raise ValueError("Versioned work orders need distinct revisions, stable IDs and an inspection verdict")
    digests = record(value["inspectionEvidence"], ("comparisonSha256", "baselineInspectionSha256",
                                                   "candidateInspectionSha256"))
    if any(not isinstance(item, str) or not re.fullmatch(r"[0-9a-f]{64}", item)
           for item in (*digests.values(), value["policySha256"], value["conditionsSha256"])):
        raise ValueError("Versioned work orders need complete SHA-256 comparison evidence")
    return value


def load_plan(path):
    plan = record(json.loads(path.read_bytes(), object_pairs_hook=unique_object),
                  ("schemaVersion", "horizonSeconds", "stations", "jobs"),
                  ("facilityId", "publishStation", "startAt", "portTide", "portWaves"))
    integer(plan["schemaVersion"], 1, 1)
    facility = plan.get("facilityId")
    if facility is not None and (not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility)):
        raise ValueError("Expected a stable facility ID")
    horizon = integer(plan["horizonSeconds"], 1, 31536000)
    start = plan.get("startAt")
    if "startAt" in plan:
        if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
            raise ValueError("Operations startAt must be a whole-second UTC timestamp")
        datetime.fromisoformat(start)
    stations = {}
    for name, station in identified(plan["stations"], 128).items():
        record(station, ("id", "capacity"))
        stations[name] = integer(station["capacity"], 1, 128)
    if "portWaves" in plan and ("portTide" not in plan or not isinstance(plan["portWaves"], dict)):
        raise ValueError("Wave gating needs the matching port tide and a wave constraint")
    tide = TideAdmission(plan["portTide"], horizon * 1000, stations, plan.get("portWaves")) if "portTide" in plan else None
    if tide is not None and (not facility or start is None):
        raise ValueError("Tide-gated operations require a port and UTC origin")
    jobs, drafts, wood_dry_mass, garment_revisions = {}, {}, {}, {}
    total_operations = 0
    items = identified(plan["jobs"], 512) if plan["jobs"] != [] else {}
    for name, job in items.items():
        record(job, ("id", "arriveSeconds", "operations"),
               ("priority", "massGrams", "draftM", "woodDryMassGrams", "garmentRevision"))
        if "garmentRevision" in job:
            if facility is None:
                raise ValueError("Versioned work orders must belong to a facility")
            garment_revisions[name] = garment_revision_metadata(job["garmentRevision"])
        if "draftM" in job:
            drafts[name] = scalar(job["draftM"], .1, 40)
        operations = job["operations"]
        if not isinstance(operations, list) or not 1 <= len(operations) <= 64:
            raise ValueError("Each job needs 1 to 64 operations")
        route = []
        for op in operations:
            record(op, ("station", "durationSeconds"))
            station = op["station"]
            if not isinstance(station, str) or station not in stations:
                raise ValueError(f"Job {name} references an unknown station")
            route.append((station, integer(op["durationSeconds"], 1, 31536000) * MILLISECONDS_PER_SECOND))
        total_operations += len(route)
        if tide is not None:
            gated = [duration for station, duration in route if station == tide.station]
            if gated and (name not in drafts or min(gated) < tide.maneuver):
                raise ValueError("Tide-gated jobs require draft and an operation at least as long as the maneuver")
        jobs[name] = (seconds_to_milliseconds(job["arriveSeconds"], horizon),
                      integer(job.get("priority", 0), -100, 100), route,
                      integer(job.get("massGrams", 0), 0, 10**12))
        if "woodDryMassGrams" in job:
            wood_dry_mass[name] = integer(job["woodDryMassGrams"], 0, jobs[name][3])
    if total_operations > 4096:
        raise ValueError("A flow scenario is limited to 4096 operations")
    station_port = plan.get("publishStation")
    if "publishStation" in plan:
        if not facility or not isinstance(station_port, str) or station_port not in stations:
            raise ValueError("Publishing service times requires a facility and a known station")
        if any(sum(station == station_port for station, _ in route) > 1 for _, _, route, _ in jobs.values()):
            raise ValueError("Each job may visit the published station at most once")
    return (horizon * MILLISECONDS_PER_SECOND, stations, jobs, facility, station_port, tide,
            drafts, start, wood_dry_mass, garment_revisions)


def run_job(_backend, _device, request):
    import simpy

    (horizon, stations, jobs, facility, station_port, tide,
     drafts, utc_start, wood_dry_mass, garment_revisions) = load_plan(request)
    env = simpy.Environment()
    resources = {name: simpy.PriorityResource(env, capacity=capacity) for name, capacity in stations.items()}
    statistics = {name: {"busySeconds": 0, "peakQueue": 0, "completedOperations": 0}
                  for name in stations}
    status = {name: {"state": "scheduled", "completedSeconds": None,
                     "waitingSeconds": 0, "station": None} for name in jobs}
    waiting, active, waiting_tide = {}, {}, {}
    tide_wait = dict.fromkeys(jobs, 0)
    gate_starts, depth_bounds = {}, {}
    service_times = {name: [None, None] for name, (_, _, route, _) in jobs.items()
                     if any(station == station_port for station, _ in route)}
    revision_events = {name: [] for name in garment_revisions}
    with Path("operations-events.jsonl").open("x", encoding="utf-8") as events:
        def event(name, state, station=None, operation=None):
            row = {"timeSeconds": seconds(env.now), "job": name, "state": state,
                   "station": station, "operation": operation}
            events.write(json.dumps(row, separators=(",", ":")) + "\n")
            if name in revision_events and state in ("started", "finished"):
                revision_events[name].append(row)

        def process(name, arrival, priority, operations):
            yield env.timeout(arrival)
            event(name, "arrived")
            for index, (station, duration) in enumerate(operations, 1):
                resource, stats = resources[station], statistics[station]
                waiting[name] = env.now
                status[name].update(state="waiting", station=station)
                event(name, "queued", station, index)
                gated = tide is not None and station == tide.station
                while True:
                    deadline = None
                    if gated:
                        admission, deadline = tide.next_start(drafts[name], env.now)
                        if admission != env.now:
                            waiting_tide[name] = env.now
                            event(name, "waiting-tide-wave" if tide.wave is not None else "waiting-tide", station, index)
                            wait_until = admission if admission is not None else horizon + 1
                            yield env.timeout(wait_until - env.now)
                            tide_wait[name] += env.now - waiting_tide.pop(name)
                    with resource.request(priority=priority) as slot:
                        stats["peakQueue"] = max(stats["peakQueue"], len(resource.queue))
                        if gated:
                            yield slot | env.timeout(max(0, deadline + 1 - env.now))
                            if not slot.triggered or env.now > deadline:
                                continue
                            minimum_depth = tide.minimum_depth(env.now)
                            if minimum_depth + 1e-9 < drafts[name] + tide.clearance:
                                raise RuntimeError("Admitted vessel did not satisfy its maneuver depth window")
                            gate_starts.setdefault(name, []).append(env.now)
                            depth_bounds.setdefault(name, []).append(minimum_depth)
                        else:
                            yield slot
                        status[name]["waitingSeconds"] += env.now - waiting.pop(name)
                        status[name]["state"] = "processing"
                        active[name] = (station, env.now)
                        if station == station_port:
                            service_times[name][0] = env.now
                        event(name, "started", station, index)
                        yield env.timeout(duration)
                        _, start = active.pop(name)
                        stats["busySeconds"] += env.now - start
                        stats["completedOperations"] += 1
                        if station == station_port:
                            service_times[name][1] = env.now
                        event(name, "finished", station, index)
                        break
            status[name].update(state="completed", completedSeconds=env.now, station=None)
            event(name, "completed")

        for name, (arrival, priority, route, _) in sorted(jobs.items(), key=lambda item: (*item[1][:2], item[0])):
            env.process(process(name, arrival, priority, route))
        # Integer millisecond ticks allow events at the exact horizon to finish.
        env.run(until=horizon + 0.5)
    for name, start in waiting.items():
        status[name]["waitingSeconds"] += horizon - start
    for name, start in waiting_tide.items():
        tide_wait[name] += horizon - start
    for station, start in active.values():
        statistics[station]["busySeconds"] += horizon - start
    with Path("operations-jobs.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["jobId", "state", "arrivalSeconds", "completedSeconds", "waitingSeconds", "station", "massGrams"])
        for name, value in status.items():
            completed = value["completedSeconds"]
            writer.writerow([name, value["state"], seconds(jobs[name][0]),
                             seconds(completed) if completed is not None else None,
                             seconds(value["waitingSeconds"]), value["station"], jobs[name][3]])
    for name, capacity in stations.items():
        stats = statistics[name]
        stats["utilization"] = stats["busySeconds"] / (horizon * capacity)
        stats["busySeconds"] = seconds(stats["busySeconds"])
    planned_mass = sum(job[3] for job in jobs.values())
    completed_mass = sum(jobs[name][3] for name, item in status.items() if item["state"] == "completed")
    files = [request.name, "operations-events.jsonl", "operations-jobs.csv"]
    if garment_revisions:
        orders = []
        for name, design in garment_revisions.items():
            result = status[name]
            completion = result["completedSeconds"]
            route = [{"station": station, "durationSeconds": seconds(duration)} for station, duration in jobs[name][2]]
            orders.append({"jobId": name, **design, "state": result["state"],
                           "arrivalSeconds": seconds(jobs[name][0]),
                           "completedSeconds": seconds(completion) if completion is not None else None,
                           "plannedOperations": route, "operationEvents": revision_events[name]})
        filename = "operations-garment-orders.json"
        report = {"schema": "panai.garment-work-orders.v1", "facilityId": facility, "orders": orders}
        Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    if tide is not None:
        report = {"facilityId": facility, "stationId": tide.station, "datum": tide.datum,
                  "maneuverSeconds": seconds(tide.maneuver), "jobs": [
                      {"jobId": name, "draftM": drafts[name], "arrivalMs": jobs[name][0],
                       "requiredDepthM": drafts[name] + tide.clearance,
                       ("tideWaitingMs" if tide.wave is None else "combinedGateWaitingMs"): tide_wait[name],
                       "admittedAtMs": gate_starts.get(name, []), "maneuverDepthLowerBoundsM": depth_bounds.get(name, [])}
                      for name in jobs if any(station == tide.station for station, _ in jobs[name][2])]}
        if tide.wave is not None:
            report["wave"] = {"transectId": tide.wave["transectId"], "maximumRegularWaveHeightM": tide.wave_limit,
                              "sampleRule": "both-endpoints-wet-and-within-limit", "eligibleWindowsMs": tide.wave_windows}
            for job_row in report["jobs"]:
                job_row["maneuverWaveSampleMaximaM"] = [tide.maneuver_wave_height(t) for t in job_row["admittedAtMs"]]
        filename = "operations-tide-admission.json"
        Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    if station_port is not None:
        service = {"schema": "panai.station-service.v1", "facilityId": facility, "stationId": station_port,
                   "horizonMs": horizon, "jobs": [{"jobId": name, "arrivalMs": jobs[name][0],
                       "massGrams": jobs[name][3], "startedMs": start, "finishedMs": end,
                       **({"woodDryMassGrams": wood_dry_mass[name]} if name in wood_dry_mass else {})}
                       for name, (start, end) in service_times.items()]}
        if utc_start is not None:
            service["startAt"] = utc_start
        if tide is not None and station_port == tide.station:
            service["maneuverMs"] = tide.maneuver
        Path("operations-station-service.json").write_text(json.dumps(service, allow_nan=False), encoding="utf-8")
        files.append("operations-station-service.json")
    return {"schemaVersion": 1, "facilityId": facility, "horizonSeconds": seconds(horizon), "jobs": len(jobs),
            "completedJobs": sum(job["state"] == "completed" for job in status.values()),
            "plannedMassGrams": planned_mass, "completedMassGrams": completed_mass,
            "unfinishedMassGrams": planned_mass - completed_mass,
            "stations": statistics, "files": files}

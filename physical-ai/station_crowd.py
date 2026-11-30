"""JuPedSim station geometry and staged passenger admission."""
from collections import defaultdict, deque
import csv
import json
import math
from pathlib import Path
import re
import runpy

schema = runpy.run_path(str(Path(__file__).with_name("physical_ai_sumo.py")))
record, scalar, integer, milliseconds, unique_object = (
    schema[k] for k in ("record", "scalar", "integer", "seconds_to_milliseconds", "unique_object")
)


def named(rows, maximum, empty=False):
    if not isinstance(rows, list) or not (0 if empty else 1) <= len(rows) <= maximum:
        raise ValueError("Expected a bounded list of named objects")
    result = {}
    for row in rows:
        name = row.get("id") if isinstance(row, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in result:
            raise ValueError("Expected unique station object IDs")
        result[name] = row
    return result


def points(values, minimum, maximum):
    if not isinstance(values, list) or not minimum <= len(values) <= maximum:
        raise ValueError("Expected a bounded list of local metre coordinates")
    for row in values:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("Expected coordinate pairs")
    return [tuple(scalar(value, -1e5, 1e5) for value in row) for row in values]


def layout(job, radius):
    from shapely import Point, Polygon

    shape = record(job["walkable"], ("boundaryM",), ("holesM",))
    holes = shape.get("holesM", [])
    if not isinstance(holes, list) or len(holes) > 16:
        raise ValueError("Expected at most 16 station obstacles")
    walk = Polygon(points(shape["boundaryM"], 3, 128), [points(ring, 3, 64) for ring in holes])
    if not walk.is_valid or walk.area < 1:
        raise ValueError("Walkable geometry must be one valid polygon with holes")
    entrances = {}
    for name, entry in named(job["entrances"], 16).items():
        record(entry, ("id", "positionsM"))
        slots = points(entry["positionsM"], 1, 32)
        if len(set(slots)) != len(slots) or any(not walk.contains(Point(p)) or
                walk.boundary.distance(Point(p)) < radius + 1e-4 for p in slots):
            raise ValueError(f"Entrance {name} has invalid spawn positions")
        entrances[name] = slots
    if sum(map(len, entrances.values())) > 128:
        raise ValueError("At most 128 station spawn positions are supported")
    exits = {}
    for name, entry in named(job["exits"], 16).items():
        record(entry, ("id", "polygonM"))
        exit_area = Polygon(points(entry["polygonM"], 3, 32))
        if not exit_area.is_valid or exit_area.area <= 0 or not walk.covers(exit_area):
            raise ValueError(f"Exit {name} must be a valid polygon inside walkable space")
        exits[name] = exit_area
    if any(exit_area.covers(Point(slot)) for slots in entrances.values() for slot in slots for exit_area in exits.values()):
        raise ValueError("Spawn points must be outside exits")
    return walk, entrances, exits


def wave_schedule(job, entrances, exits, step_ms, steps):
    schedule = []
    planned = {}
    for name, wave in named(job["waves"], 128, empty=True).items():
        record(wave, ("id", "count", "entranceId", "exitId", "releaseSeconds"))
        entrance, exit_name = wave["entranceId"], wave["exitId"]
        if not isinstance(entrance, str) or entrance not in entrances or not isinstance(exit_name, str) or exit_name not in exits:
            raise ValueError(f"Wave {name} references an unknown entrance or exit")
        release = milliseconds(wave["releaseSeconds"], steps * step_ms / 1000)
        count = integer(wave["count"], 1, 1000)
        planned[name] = {"id": name, "releaseMs": release, "planned": count, "admitted": 0, "exited": 0}
        schedule.append(((release+step_ms-1)//step_ms, name, entrance, exit_name, count))
    people = sum(item["planned"] for item in planned.values())
    if people > 1000 or people * steps > 3000000:
        raise ValueError("Passenger simulation is limited to 1000 people and 3000000 person steps")
    return deque(sorted(schedule)), planned, people


class SpawnSpace:
    def __init__(self, positions, clearance):
        self.size = clearance
        self.cells = defaultdict(list)
        for point in positions:
            self.occupy(point)

    def key(self, point):
        return tuple(math.floor(value / self.size) for value in point)

    def occupy(self, point):
        self.cells[self.key(point)].append(point)

    def clear(self, point):
        x, y = self.key(point)
        return all(math.dist(point, previous) >= self.size for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   for previous in self.cells.get((x+dx, y+dy), ()))


def run_job(_backend, _device, request):
    import jupedsim as jps

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "stationId", "stepSeconds", "steps", "sampleEverySteps",
                  "walkable", "entrances", "exits", "waves", "agent"),
                 ("railArrivals", "railDepartures", "unreleasedRailPassengers"))
    integer(job["schemaVersion"], 1, 1)
    station = job["stationId"]
    if not isinstance(station, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", station):
        raise ValueError("Expected a stable station ID")
    dt = scalar(job["stepSeconds"], .01, .1)
    step_ms = milliseconds(dt, .1)
    steps = integer(job["steps"], 1, 60000)
    sample = integer(job["sampleEverySteps"], 1, steps)
    agent = record(job["agent"], ("radiusM", "desiredSpeedMps", "timeGapSeconds"))
    radius = scalar(agent["radiusM"], .12, .4)
    speed = scalar(agent["desiredSpeedMps"], .2, 3)
    gap = scalar(agent["timeGapSeconds"], .2, 3)
    area, entrances, exits = layout(job, radius)
    schedule, waves, total = wave_schedule(job, entrances, exits, step_ms, steps)
    arrivals = job.get("railArrivals")
    if "railArrivals" in job:
        if not isinstance(arrivals, dict) or arrivals.keys() != waves.keys():
            raise ValueError("Rail passenger waves must match the archived arrival keys")
        for name, arrival in arrivals.items():
            integer(arrival, 0, waves[name]["releaseMs"])
    departures = job.get("railDepartures")
    released_by_departure = {}
    unreleased = 0
    if "railDepartures" in job:
        if arrivals is None or not isinstance(departures, dict) or departures.keys() != arrivals.keys():
            raise ValueError("Departure checks require one deadline per released rail wave")
        unreleased = integer(job.get("unreleasedRailPassengers"), 0, 1000 - total)
        for name, departure in departures.items():
            if departure is not None:
                integer(departure, arrivals[name], 7200000)
                released_by_departure[name] = 0
    elif "unreleasedRailPassengers" in job:
        raise ValueError("Unreleased rail passengers require a departure check")
    sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=area, dt=dt)
    stages = {name: sim.add_exit_stage(polygon) for name, polygon in exits.items()}
    journeys = {name: sim.add_journey(jps.JourneyDescription([stage])) for name, stage in stages.items()}
    queued = {name: deque() for name in entrances}
    active, positions = {}, {}
    native_index_positions = {}
    peak_queue = peak_active = completed = 0
    last_exit = None
    with (Path("crowd-events.csv").open("x", newline="", encoding="utf-8") as event_file,
          Path("crowd-state.csv").open("x", newline="", encoding="utf-8") as trace_file):
        events, trace = csv.writer(event_file), csv.writer(trace_file)
        events.writerow(["timeMs", "waveId", "agentId", "event", "count"])
        trace.writerow(["timeMs", "agentId", "waveId", "xM", "yM"])
        for tick in range(steps+1):
            now = tick * step_ms
            while schedule and schedule[0][0] <= tick:
                _, name, entrance, exit_name, count = schedule.popleft()
                queued[entrance].extend((name, exit_name) for _ in range(count))
                events.writerow([now, name, "", "released", count])
            if any(queued.values()):
                # JuPedSim validates additions against the neighbour index built before its last motion update.
                free = SpawnSpace((*positions.values(), *native_index_positions.values()), 2*radius + .015)
                for entrance, slots in entrances.items():
                    line = queued[entrance]
                    for point in slots:
                        if not line:
                            break
                        if not free.clear(point):
                            continue
                        name, exit_name = line.popleft()
                        identity = sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
                            position=point, radius=radius, desired_speed=speed, time_gap=gap,
                            journey_id=journeys[exit_name], stage_id=stages[exit_name]))
                        active[identity] = name
                        positions[identity] = point
                        free.occupy(point)
                        waves[name]["admitted"] += 1
                        events.writerow([now, name, identity, "admitted", 1])
            peak_queue = max(peak_queue, sum(map(len, queued.values())))
            peak_active = max(peak_active, len(active))
            if tick % sample == 0 or tick == steps:
                trace.writerows([now, identity, active[identity], *point] for identity, point in positions.items())
            if tick == steps:
                break
            native_index_positions = positions
            sim.iterate()
            positions = {item.id: item.position for item in sim.agents()}
            if any(not all(map(math.isfinite, point)) for point in positions.values()):
                raise RuntimeError("JuPedSim returned nonfinite coordinates")
            for identity in sorted(active.keys()-positions.keys()):
                name = active.pop(identity)
                waves[name]["exited"] += 1
                completed += 1
                last_exit = now + step_ms
                if arrivals is not None:
                    waves[name]["lastExitMs"] = last_exit
                if name in released_by_departure and last_exit <= departures[name]:
                    released_by_departure[name] += 1
                events.writerow([last_exit, name, identity, "exited", 1])
    waiting = sum(map(len, queued.values()))
    if sum(item["admitted"] for item in waves.values()) != completed + len(active):
        raise RuntimeError("Passenger counts did not balance")
    if total != completed + len(active) + waiting:
        raise RuntimeError("Station demand counts did not balance")
    result = {"stationId": station, "plannedPassengers": total, "exitedPassengers": completed,
              "activePassengersAtStop": len(active), "waitingPassengersAtStop": waiting,
              "peakActivePassengers": peak_active, "peakWaitingPassengers": peak_queue,
              "lastExitMs": last_exit, "horizonMs": steps*step_ms, "waves": list(waves.values())}
    files = [request.name, "crowd-events.csv", "crowd-state.csv"]
    if arrivals is not None:
        filename = "crowd-clearance.json"
        trains = []
        for name, wave in waves.items():
            last = wave.get("lastExitMs")
            row = {"trainId": name, "arrivalMs": arrivals[name], "planned": wave["planned"],
                   "exited": wave["exited"], "lastExitMs": last}
            if departures is not None:
                deadline = departures[name]
                margin = deadline - last if deadline is not None and wave["exited"] == wave["planned"] else None
                row.update(departureMs=deadline, exitedByDeparture=released_by_departure.get(name),
                           clearanceMarginMs=margin)
            trains.append(row)
        report = {"schema": "panai.crowd-clearance.v1", "stationId": station,
                  "horizonMs": steps * step_ms, "trains": trains}
        if departures is not None:
            margins = [row["clearanceMarginMs"] for row in trains if row["clearanceMarginMs"] is not None]
            ready = sum(margin >= 0 for margin in margins)
            unresolved = sum(row["departureMs"] is None or
                             (row["departureMs"] > steps * step_ms and row["exited"] < row["planned"]) for row in trains)
            result["departureReadiness"] = {"checkedTrains": len(trains), "readyTrains": ready,
                "unresolvedTrains": unresolved, "unreleasedPassengers": unreleased,
                "allReady": bool(trains) and ready == len(trains) and unreleased == 0,
                "minimumClearanceMarginMs": min(margins) if margins else None}
        Path(filename).write_text(json.dumps(report, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    return {**result, "files": files}

"""Replay the public Net3 distribution benchmark through PanAI hydraulic events."""

import argparse
from contextlib import closing
import csv
import hashlib
import json
import math
from pathlib import Path
import runpy

import wntr
from wntr.epanet.toolkit import ENepanet


HORIZON_SECONDS = 24 * 3600


def write_series(path, keys, frames, values):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["timeSeconds", "eventDurationSeconds", *keys])
        writer.writerows([frame.time, frame.duration, *[values(frame, key) for key in keys]]
                         for frame in frames)


def simulate(source, output, demand_multiplier, event_frames, pump_reading):
    network = wntr.network.WaterNetworkModel(str(source))
    junctions = network.junction_name_list
    tanks = network.tank_name_list
    pumps = network.pump_name_list
    ends = {name: (link.start_node_name, link.end_node_name) for name, link in network.links()}
    network.options.time.duration = HORIZON_SECONDS
    network.options.hydraulic.demand_multiplier = demand_multiplier
    network.options.hydraulic.demand_model = "PDD"
    network.options.hydraulic.minimum_pressure = 0.
    network.options.hydraulic.required_pressure = 20.
    network.options.quality.parameter = "NONE"
    output.mkdir()
    inp = output / "hydraulic.inp"
    wntr.network.write_inpfile(network, str(inp), units="LPS", version=2.2)
    toolkit = ENepanet(version=2.2)
    toolkit.ENopen(str(inp), str(output/"hydraulic.rpt"), str(output/"hydraulic.bin"))
    try:
        with closing(event_frames(toolkit, network.node_name_list, ends, tanks, HORIZON_SECONDS)) as events:
            frames = list(events)
    finally:
        toolkit.ENclose()

    if sum(f.duration for f in frames)!=HORIZON_SECONDS or any(
        a.time+a.duration!=b.time for a,b in zip(frames,frames[1:])
    ):
        raise RuntimeError("Incomplete hydraulic event timeline")
    balance_error = 0.
    for frame in frames:
        balance = dict.fromkeys(network.node_name_list, 0.)
        for link,(start,end) in ends.items():
            balance[start] -= frame.flow[link]
            balance[end] += frame.flow[link]
        balance_error = max(balance_error, max(abs(balance[n]-frame.demand[n]) for n in junctions))
    if not math.isfinite(balance_error) or balance_error > 1e-5:
        raise RuntimeError("Junction continuity check failed")

    def power(frame, name):
        # The public Net3 file specifies a global pump efficiency of 75%.
        return pump_reading(frame, name, ends[name], .75)[3]

    write_series(output/"pressures-m.csv", junctions, frames, lambda f,n: f.pressure[n])
    write_series(output/"flows-lps.csv", list(ends), frames, lambda f,n: f.flow[n]*1000)
    write_series(output/"tank-levels-m.csv", tanks, frames, lambda f,n: f.head[n]-network.get_node(n).elevation)
    write_series(output/"pump-status.csv", pumps, frames, lambda f,n: int(f.link_status[n]))
    write_series(output/"pump-power-w.csv", pumps, frames, power)
    return {
        "demandMultiplier": demand_multiplier,
        "hydraulicEvents": len(frames),
        "minimumPressureM": min(frame.pressure[n] for frame in frames for n in junctions),
        "deliveredWaterM3": math.fsum(f.duration*math.fsum(f.demand[n] for n in junctions) for f in frames),
        "pumpEnergyKWh": math.fsum(f.duration*math.fsum(power(f,n) for n in pumps) for f in frames)/3.6e6,
        "maximumJunctionBalanceErrorLps": balance_error*1000,
    }


def run(source, worker, output):
    hydraulic = runpy.run_path(str(worker))
    network = wntr.network.WaterNetworkModel(str(source))
    if set(network.reservoir_name_list)!={"Lake","River"} or len(network.junction_name_list)!=92:
        raise ValueError("Expected EPA Net3 with its two sources and 92 junctions")
    output.mkdir()
    geometry = {
        "nodes": [{"id": name, "kind": node.node_type, "xy": list(node.coordinates)}
                  for name,node in network.nodes()],
        "links": [{"id":name, "kind":link.link_type, "start":link.start_node_name,
                   "end":link.end_node_name, "vertices":list(link.vertices)}
                  for name,link in network.links()],
    }
    (output/"network.json").write_text(json.dumps(geometry,indent=2)+"\n")
    scenarios = (("baseline",1.),("higher-demand",1.15))
    summary = {
        "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "durationSeconds": HORIZON_SECONDS,
        "junctions": len(network.junction_name_list),
        "pipes": len(network.pipe_name_list),
        "tanks": len(network.tank_name_list),
        "pumps": len(network.pump_name_list),
        "scenarios": {label: simulate(source,output/label,factor,
                                      hydraulic["event_frames"],hydraulic["pump_reading"])
                      for label,factor in scenarios},
    }
    (output/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    print(json.dumps(summary,allow_nan=False))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Public EPA Net3 INP")
    parser.add_argument("worker", type=Path, help="Installed PanAI physical_ai_hydraulic_network.py")
    parser.add_argument("output", type=Path, help="New output directory")
    args=parser.parse_args()
    run(args.input.resolve(strict=True),args.worker.resolve(strict=True),args.output)

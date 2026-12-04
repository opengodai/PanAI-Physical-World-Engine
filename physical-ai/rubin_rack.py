"""Replay a synthetic tensor-parallel decode workload on a Rubin-inspired rack."""

import argparse
import json
from collections import deque
from dataclasses import asdict, dataclass
from functools import lru_cache
from heapq import heappop, heappush
from math import expm1, floor
from pathlib import Path
from statistics import mean, quantiles

CPU_COUNT = 36
GPU_COUNT = 72
GROUP_SIZE = 8
# Decimal units: 1 TB/s == 1 MB/us, 1 PFLOP/s == 1 GFLOP/us.
HBM_REFERENCE = 19.2
NVLINK_REFERENCE = 216.0
TENSOR_REFERENCE = 4.0


def simulate(hbm, nvlink, frequency_ratio=1.0):
    cpus = [0.0] * CPU_COUNT
    waiting = [deque() for _ in range(GPU_COUNT // GROUP_SIZE)]
    busy = [False] * len(waiting)
    transitions = []
    fabric_free = 0.0
    events = []
    batches = []

    def event(batch, arrival, start, duration, stage, device):
        end = start + duration
        events.append(
            {
                "batch": batch,
                "stage": stage,
                "device": device,
                "readyUs": arrival,
                "startUs": start,
                "endUs": end,
            }
        )
        return end

    # FCFS host submission. Each group owns its GPU workers until its collective completes.
    for batch in range(27):
        arrival = (batch // 9) * 55
        cpu = (batch % len(waiting)) * GROUP_SIZE // 2
        ready = event(
            batch, arrival, max(arrival, cpus[cpu]), 8 + batch % 4, "CPU", cpu
        )
        cpus[cpu] = ready
        heappush(transitions, (ready, batch, "submit"))

    def start_work(now, batch, ready):
        group = batch % len(waiting)
        busy[group] = True
        read = 612 + (batch % 5) * 48
        flops = 118 + (batch % 3) * 18
        first = group * GROUP_SIZE
        for gpu in range(first, first + GROUP_SIZE):
            memory_done = event(batch, ready, now, read / (hbm * frequency_ratio), "HBM", gpu)
            barrier = event(
                batch, memory_done, memory_done, flops / (TENSOR_REFERENCE * frequency_ratio), "Tensor", gpu
            )
        heappush(transitions, (barrier, batch, "barrier"))

    while transitions:
        now, batch, kind = heappop(transitions)
        group = batch % len(waiting)
        if kind == "submit":
            if busy[group]:
                waiting[group].append((batch, now))
            else:
                start_work(now, batch, now)
            continue
        if kind == "release":
            busy[group] = False
            if waiting[group]:
                next_batch, ready = waiting[group].popleft()
                start_work(now, next_batch, ready)
            continue

        # One ring all-reduce. Each endpoint sends and receives 2(p-1)/p times the tensor.
        tensor = 64 + (batch % 4) * 8
        endpoint_mb = 2 * (GROUP_SIZE - 1) / GROUP_SIZE * tensor
        exchange_mb = 2 * GROUP_SIZE * endpoint_mb
        # A single shared fabric service lane, with a per-GPU bidirectional ceiling.
        link_time = max(exchange_mb / nvlink, 2 * endpoint_mb / (nvlink / GPU_COUNT))
        fabric_free = event(batch, now, max(now, fabric_free), link_time, "NVLink", 0)
        heappush(transitions, (fabric_free, batch, "release"))
        batches.append(
            {
                "batch": batch,
                "arrivalUs": (batch // 9) * 55,
                "finishUs": fabric_free,
                "hbmMB": (612 + (batch % 5) * 48) * GROUP_SIZE,
                "fabricEndpointMB": exchange_mb,
            }
        )

    makespan = fabric_free
    latencies = [b["finishUs"] - b["arrivalUs"] for b in batches]
    return {
        "hbmTBps": hbm,
        "nvlinkTBps": nvlink,
        "batches": batches,
        "events": events,
        "makespanUs": makespan,
        "meanLatencyUs": mean(latencies),
        "p95LatencyUs": quantiles(latencies, n=20, method="inclusive")[18],
        "tensorUtilization": sum(
            e["endUs"] - e["startUs"] for e in events if e["stage"] == "Tensor"
        )
        / (GPU_COUNT * makespan),
        "fabricUtilization": sum(
            e["endUs"] - e["startUs"] for e in events if e["stage"] == "NVLink"
        )
        / makespan,
    }


@dataclass(frozen=True)
class ThermalCase:
    inlet_c: float
    coolant_kg_s: float
    rack_power_limit_w: float
    hot_threshold_c: float = 68.0
    stop_threshold_c: float = 78.0


THERMAL_CASES = {
    "Nominal cooling": ThermalCase(26.0, 1.25, 45000.0),
    "Warm inlet and low flow": ThermalCase(61.0, 0.25, 45000.0),
    "Restricted rack supply": ThermalCase(26.0, 1.25, 11600.0),
}
THERMAL_STEP_S = 0.25
GPU_HEAT_CAPACITY_J_K = 90.0
GPU_TO_COOLANT_K_W = 0.022
COOLANT_HEAT_CAPACITY_J_KG_K = 4180.0
GPU_IDLE_W = 100.0
GPU_HBM_DYNAMIC_W = 380.0
GPU_TENSOR_DYNAMIC_W = 850.0
RACK_AUXILIARY_W = 3600.0
FREQUENCY_LEVELS = (1.0, 0.85, 0.70, 0.55)


@lru_cache(maxsize=len(FREQUENCY_LEVELS))
def thermal_workload(frequency):
    trace = simulate(HBM_REFERENCE, NVLINK_REFERENCE, frequency)
    group_count = GPU_COUNT // GROUP_SIZE
    dynamic_j = [0.0] * group_count
    for event in trace["events"]:
        if event["stage"] not in ("Tensor", "HBM"):
            continue
        power = GPU_TENSOR_DYNAMIC_W if event["stage"] == "Tensor" else GPU_HBM_DYNAMIC_W
        duration_s = (event["endUs"] - event["startUs"]) * 1e-6
        dynamic_j[event["device"] // GROUP_SIZE] += power * frequency**3 * duration_s / GROUP_SIZE
    return trace["makespanUs"] * 1e-6, trace["p95LatencyUs"], tuple(dynamic_j)


def simulate_thermal(case):
    """Advance whole decode traces in fixed control windows and close the heat balance."""
    group_count = GPU_COUNT // GROUP_SIZE
    temperatures = [case.inlet_c] * group_count
    inlet = case.inlet_c
    coolant_w_k = case.coolant_kg_s * COOLANT_HEAT_CAPACITY_J_KG_K
    # Each group has a parallel coolant branch. The mean branch coolant rise
    # above inlet adds half its inverse heat capacity rate to the resistance.
    resistance = GPU_TO_COOLANT_K_W + GPU_COUNT / (2 * coolant_w_k)
    response = -expm1(-THERMAL_STEP_S / (resistance * GPU_HEAT_CAPACITY_J_K))
    idle_rack_w = RACK_AUXILIARY_W + GPU_COUNT * GPU_IDLE_W
    if case.rack_power_limit_w < idle_rack_w:
        raise ValueError("Rack power limit is below idle demand")
    pending = 0
    windows = []
    for index in range(100):
        # Five seconds of low load, a fifteen-second step, then five seconds of low load.
        arrivals = 100 if 20 <= index < 80 else 10
        pending += arrivals
        frequency = 0.0
        traces = 0
        p95_us = None
        per_gpu_w = [GPU_IDLE_W] * group_count
        hottest = max(temperatures)
        thermal_limit = 0.0 if hottest >= case.stop_threshold_c else (
            0.70 if hottest >= case.hot_threshold_c else 1.0
        )
        for candidate in FREQUENCY_LEVELS:
            if candidate > thermal_limit:
                continue
            duration_s, latency_us, dynamic_j = thermal_workload(candidate)
            count = min(pending, floor(THERMAL_STEP_S / duration_s))
            rack_dynamic_j = sum(dynamic_j) * GROUP_SIZE
            count = min(count, floor((case.rack_power_limit_w - idle_rack_w)
                                     * THERMAL_STEP_S / rack_dynamic_j))
            if count > traces:
                frequency, traces, p95_us = candidate, count, latency_us
                per_gpu_w = [GPU_IDLE_W + energy * traces / THERMAL_STEP_S for energy in dynamic_j]

        updated = [temperature + (inlet + resistance * power - temperature) * response
                   for temperature, power in zip(temperatures, per_gpu_w)]
        stored_j = (GROUP_SIZE * GPU_HEAT_CAPACITY_J_K *
                    sum(after - before for before, after in zip(temperatures, updated)))
        rack_power_w = RACK_AUXILIARY_W + GROUP_SIZE * sum(per_gpu_w)
        input_j = rack_power_w * THERMAL_STEP_S
        # Integrate the RC heat flux independently from the stored-energy calculation.
        decay_integral = response * resistance * GPU_HEAT_CAPACITY_J_K
        gpu_heat_j = GROUP_SIZE * sum(
            power * THERMAL_STEP_S + ((temperature - inlet) / resistance - power) * decay_integral
            for temperature, power in zip(temperatures, per_gpu_w)
        )
        cooling_j = gpu_heat_j + RACK_AUXILIARY_W * THERMAL_STEP_S
        pending -= traces
        temperatures = updated
        windows.append({
            "endTimeS": (index + 1) * THERMAL_STEP_S,
            "arrivedTraces": arrivals, "completedTraces": traces, "pendingTraces": pending,
            "gpuFrequencyRatio": frequency, "activeTraceP95LatencyUs": p95_us,
            "thermalFrequencyCeiling": thermal_limit, "rackPowerLimitW": case.rack_power_limit_w,
            "rackPowerW": rack_power_w, "groupTemperatureC": temperatures,
            "coolantOutletC": inlet + cooling_j / (THERMAL_STEP_S * coolant_w_k),
            "rackInputEnergyJ": input_j, "storedEnergyChangeJ": stored_j,
            "removedHeatJ": cooling_j, "energyBalanceErrorJ": input_j - stored_j - cooling_j,
        })
    return {
        "case": asdict(case), "windows": windows,
        "peakGpuTemperatureC": max(max(window["groupTemperatureC"]) for window in windows),
        "peakRackPowerW": max(window["rackPowerW"] for window in windows),
        "maximumPendingTraces": max(window["pendingTraces"] for window in windows),
        "completedBatches": 27 * sum(window["completedTraces"] for window in windows),
        "peakLoadBatchesPerSecond": 27 * sum(window["completedTraces"] for window in windows[20:80]) / 15,
        "thermalThrottleWindows": sum(window["thermalFrequencyCeiling"] < 1 for window in windows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New JSON file for all three run traces"
    )
    parser.add_argument("--thermal", action="store_true", help="Include the coupled power and cooling cases")
    args = parser.parse_args()
    runs = {
        "Reference ceilings": simulate(HBM_REFERENCE, NVLINK_REFERENCE),
        "Half HBM bandwidth": simulate(HBM_REFERENCE / 2, NVLINK_REFERENCE),
        "Half NVLink bandwidth": simulate(HBM_REFERENCE, NVLINK_REFERENCE / 2),
    }
    result = {"cpuCount": CPU_COUNT, "gpuCount": GPU_COUNT, "runs": runs}
    if args.thermal:
        result["thermal"] = {
            "schema": "panai.rubin-reference-thermal.v1", "stepS": THERMAL_STEP_S,
            "assumptions": {
                "gpuHeatCapacityJK": GPU_HEAT_CAPACITY_J_K,
                "gpuToCoolantResistanceKW": GPU_TO_COOLANT_K_W,
                "coolantHeatCapacityJKgK": COOLANT_HEAT_CAPACITY_J_KG_K,
                "rackAuxiliaryPowerW": RACK_AUXILIARY_W, "gpuIdlePowerW": GPU_IDLE_W,
                "gpuHbmDynamicPowerW": GPU_HBM_DYNAMIC_W, "gpuTensorDynamicPowerW": GPU_TENSOR_DYNAMIC_W,
                "perGpuParallelCooling": True, "gpuDynamicPowerFrequencyExponent": 3,
            },
            "cases": {name: simulate_thermal(case) for name, case in THERMAL_CASES.items()},
        }
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()

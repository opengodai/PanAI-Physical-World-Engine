"""Replay a synthetic tensor-parallel decode workload on a Rubin-inspired rack."""

import argparse
import json
from collections import deque
from heapq import heappop, heappush
from pathlib import Path
from statistics import mean, quantiles

CPU_COUNT = 36
GPU_COUNT = 72
GROUP_SIZE = 8
# Decimal units: 1 TB/s == 1 MB/us, 1 PFLOP/s == 1 GFLOP/us.
HBM_REFERENCE = 19.2
NVLINK_REFERENCE = 216.0
TENSOR_REFERENCE = 4.0


def simulate(hbm, nvlink):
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
            memory_done = event(batch, ready, now, read / hbm, "HBM", gpu)
            barrier = event(
                batch, memory_done, memory_done, flops / TENSOR_REFERENCE, "Tensor", gpu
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New JSON file for all three run traces"
    )
    args = parser.parse_args()
    runs = {
        "Reference ceilings": simulate(HBM_REFERENCE, NVLINK_REFERENCE),
        "Half HBM bandwidth": simulate(HBM_REFERENCE / 2, NVLINK_REFERENCE),
        "Half NVLink bandwidth": simulate(HBM_REFERENCE, NVLINK_REFERENCE / 2),
    }
    with args.output.open("x") as stream:
        json.dump(
            {"cpuCount": CPU_COUNT, "gpuCount": GPU_COUNT, "runs": runs},
            stream,
            indent=2,
        )
        stream.write("\n")


if __name__ == "__main__":
    main()

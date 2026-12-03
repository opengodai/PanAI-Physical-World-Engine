"""Vectorized Newton rollouts of one world scene with reproducible resets."""

import json
import math
from pathlib import Path
import random
import runpy
import time


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def rollout(model, dt, steps, every, shared_actions, overrides, indices, jitter, generator, state_for_body, stream, episode):
    import newton

    state, next_state = model.state(), model.state()
    if jitter:
        poses = state.body_q.numpy()
        for lane in indices:
            dx, dy = generator.uniform(-jitter, jitter), generator.uniform(-jitter, jitter)
            for index in lane.values():
                poses[index, 0] += dx
                poses[index, 1] += dy
        state.body_q.assign(poses)
    solver, control = newton.solvers.SolverXPBD(model), model.control()
    collision = newton.CollisionPipeline(model)
    contacts = collision.contacts()
    for step in range(steps + 1):
        lane_actions = overrides.get(step, ())
        shared = shared_actions.get(step, {})
        sampled = step % every == 0 or step == steps
        if sampled or lane_actions or shared:
            speeds = state.body_qd.numpy()
        if sampled:
            poses = state.body_q.numpy()
            frame = [{"world": lane, "bodies": {name: state_for_body(poses[i, :3], poses[i, 3:], speeds[i, :3], speeds[i, 3:])
                                              for name, i in mapping.items()}}
                     for lane, mapping in enumerate(indices)]
            stream.write(json.dumps({"episode": episode, "step": step, "timeSeconds": step * dt, "worlds": frame},
                                    allow_nan=False, separators=(",", ":")) + "\n")
        if step == steps:
            break
        if shared or lane_actions:
            for mapping in indices:
                for name, velocity in shared.items():
                    speeds[mapping[name], :3] = velocity
            for lane, name, velocity in lane_actions:
                speeds[indices[lane][name], :3] = velocity
            state.body_qd.assign(speeds)
        state.clear_forces()
        collision.collide(state, contacts)
        solver.step(state, next_state, control, contacts, dt)
        state, next_state = next_state, state


def run_job(_backend, device, request):
    import newton
    import warp as wp

    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    payload = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](payload, ("schemaVersion", "scene", "worlds", "episodes", "seed", "sampleEverySteps"),
                    ("horizontalJitterM", "actionsByWorld"))
    integer(payload["schemaVersion"], 1, 1)
    count = integer(payload["worlds"], 1, 256)
    episodes = integer(payload["episodes"], 1, 32)
    seed = integer(payload["seed"], 0, 2**32 - 1)
    dt, steps, gravity, ground, bodies, shared_actions = world["parse_scene"](payload["scene"])
    every = integer(payload["sampleEverySteps"], 1, steps)
    jitter = world["scalar"](payload.get("horizontalJitterM", 0), 0, 2)
    if episodes * count * steps > 250000 or episodes * count * (1 + math.ceil(steps / every)) * len(bodies) > 16384:
        raise ValueError("Newton rollout exceeds the batch or archive budget")
    overrides, seen = {}, set()
    extra = payload.get("actionsByWorld", [])
    if not isinstance(extra, list) or len(extra) > 1024:
        raise ValueError("Expected at most 1024 per-world actions")
    for action in extra:
        world["record"](action, ("world", "step", "body", "setVelocityMps"))
        lane, step = integer(action["world"], 0, count - 1), integer(action["step"], 0, steps - 1)
        name = action["body"]
        if not isinstance(name, str) or name not in bodies or (lane, step, name) in seen:
            raise ValueError("Per-world actions require unique world, step and body combinations")
        seen.add((lane, step, name))
        overrides.setdefault(step, []).append((lane, name, world["vector"](action["setVelocityMps"], -25, 25)))

    template = newton.ModelBuilder(gravity=(0, 0, gravity))
    world["newton_boxes"](template, bodies, newton, wp)
    builder = newton.ModelBuilder(gravity=(0, 0, gravity))
    if ground:
        builder.add_ground_plane()
    builder.replicate(template, count)
    model = builder.finalize(device=device)
    if model.world_count != count:
        raise RuntimeError("Newton did not create the requested independent worlds")
    lanes = [[] for _ in range(count)]
    for index, lane in enumerate(model.body_world.numpy().tolist()):
        if not 0 <= lane < count:
            raise RuntimeError("Newton assigned a dynamic body outside the requested worlds")
        lanes[lane].append(index)
    if any(len(lane) != len(bodies) for lane in lanes):
        raise RuntimeError("The Newton world body layout changed during replication")
    indices = [dict(zip(bodies, lane)) for lane in lanes]
    generator = random.Random(seed)
    trajectory = Path("newton-batch-trajectories.jsonl")
    start = time.monotonic()
    with trajectory.open("x", encoding="utf-8") as stream:
        for episode in range(episodes):
            rollout(model, dt, steps, every, shared_actions, overrides, indices, jitter, generator,
                    world["body_state"], stream, episode)
    elapsed = time.monotonic() - start
    info = {"schema": "panai.newton-batch.v1", "device": device, "worlds": count, "episodes": episodes, "stepsPerEpisode": steps,
            "dtSeconds": dt, "seed": seed, "sampleEverySteps": every, "environmentSteps": episodes * count * steps,
            "rolloutAndArchiveWallSeconds": elapsed, "trajectory": trajectory.name}
    receipt = Path("newton-batch.json")
    receipt.write_text(json.dumps(info, allow_nan=False) + "\n", encoding="utf-8")
    return {**info, "files": [request.name, trajectory.name, receipt.name]}

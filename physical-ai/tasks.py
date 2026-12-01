"""Provider-specific reference jobs, executed under the selected upstream runtime."""
import csv
import hashlib
from importlib import import_module
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import runpy
import subprocess
import sys

STEP = 0.005
STEPS = 30


def trajectory(samples):
    rows = [(index * STEP, *map(float, position)) for index, position in enumerate(samples)]
    if len(rows) != STEPS + 1 or not all(math.isfinite(value) for row in rows for value in row):
        raise RuntimeError("The simulator produced an invalid trajectory")
    dropped = rows[0][3] - rows[-1][3]
    expected = 0.5 * 9.81 * (STEPS * STEP) ** 2
    if abs(dropped - expected) > 0.02:
        raise RuntimeError(f"Free fall disagrees with the gravity reference: {dropped} m")
    with Path("trajectory.csv").open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["time_s", "x_m", "y_m", "z_m"])
        writer.writerows(rows)
    return {"steps": STEPS, "dtSeconds": STEP, "dropMeters": dropped, "referenceMeters": expected,
            "files": ["trajectory.csv"]}


def newton_scene(device):
    import newton
    import warp as wp

    builder = newton.ModelBuilder()
    body = builder.add_body(xform=wp.transform(wp.vec3(0, 0, 1), wp.quat_identity()))
    builder.add_shape_box(body, hx=0.05, hy=0.05, hz=0.05)
    model = builder.finalize(device=device)
    state, next_state = model.state(), model.state()
    solver = newton.solvers.SolverXPBD(model)
    control = model.control()
    samples = [state.body_q.numpy()[body, :3].copy()]
    for _ in range(STEPS):
        state.clear_forces()
        solver.step(state, next_state, control, None, STEP)
        state, next_state = next_state, state
        samples.append(state.body_q.numpy()[body, :3].copy())
    return trajectory(samples)


def genesis_scene(device):
    import genesis as gs

    gs.init(backend=gs.cpu if device == "cpu" else gs.cuda, logging_level="warning")
    scene = gs.Scene(sim_options=gs.options.SimOptions(dt=STEP, gravity=(0, 0, -9.81)),
                     show_viewer=False)
    body = scene.add_entity(gs.morphs.Box(pos=(0, 0, 1), size=(0.1, 0.1, 0.1)))
    scene.build()
    samples = [body.get_pos().detach().cpu().tolist()]
    for _ in range(STEPS):
        scene.step()
        samples.append(body.get_pos().detach().cpu().tolist())
    return trajectory(samples)


def isaac_scene(_device):
    from isaacsim import SimulationApp

    app = SimulationApp({"headless": True})
    try:
        import numpy as np
        from isaacsim.core.api import World
        from isaacsim.core.api.objects import DynamicCuboid

        world = World(physics_dt=STEP, rendering_dt=STEP, stage_units_in_meters=1.0)
        physics = world.get_physics_context()
        physics.enable_gpu_dynamics(True)
        physics.set_broadphase_type("GPU")
        body = world.scene.add(DynamicCuboid("/World/PanAIBox", position=np.array([0., 0., 1.]),
                                             size=0.1, mass=1.0))
        world.reset()
        if not physics.is_gpu_dynamics_enabled():
            raise RuntimeError("Isaac Sim did not enable GPU dynamics")
        samples = [body.get_world_pose()[0].copy()]
        for _ in range(STEPS):
            world.step(render=False)
            samples.append(body.get_world_pose()[0].copy())
        return trajectory(samples)
    finally:
        app.close()


def artifact_paths(root, pattern):
    paths = [p for p in sorted(root.rglob(pattern)) if p.is_file() and not p.is_symlink() and p.stat().st_size > 0]
    if not paths:
        raise RuntimeError(f"Native task produced no {pattern} artifact")
    return [p.as_posix() for p in paths]


def isaac_train(device):
    from isaaclab_rl.entrypoints import run_train_cli

    status = run_train_cli(["--task", "Isaac-Cartpole-Direct", "--rl_library", "rsl_rl", "--num_envs", "32",
                            "--max_iterations", "1", "--seed", "42", "--device", device,
                            "physics=newton_mjwarp", f"agent.device={device}"])
    if status != 0:
        raise RuntimeError(f"Isaac Lab training returned {status}")
    return {"task": "Isaac-Cartpole-Direct", "iterations": 1, "files": artifact_paths(Path("."), "*.pt")}


def mujoco_train(device):
    command = [sys.executable, "-I", "-B", "-m", "mujoco_playground.rl.rsl_rl.train",
               "--env=SO101PickCube", f"--device={device}", "--seed=42", "--logdir=training",
               "--wp_kernel_cache_dir=", '--overrides={"nworld":32,"max_iterations":1}']
    subprocess.run(command, check=True)
    return {"task": "SO101PickCube", "iterations": 1, "files": artifact_paths(Path("training"), "*.pt")}


def cosmos_inference(device):
    import torch
    from diffusers import Cosmos3OmniPipeline
    from PIL import Image

    checkpoint = Path(os.environ["PANAI_COSMOS_CHECKPOINT"])
    pipeline = Cosmos3OmniPipeline.from_pretrained(checkpoint, dtype=torch.bfloat16,
                                                   local_files_only=True, enable_safety_checker=True)
    pipeline.enable_model_cpu_offload(device=device)
    output = pipeline(prompt="A stationary robot arm above a red cube on a clean workbench.",
                      num_frames=1, height=256, width=448, num_inference_steps=4,
                      generator=torch.Generator(device=device).manual_seed(42), output_type="pil")
    frame = output.video[0]
    if not isinstance(frame, Image.Image) or frame.size != (448, 256):
        raise RuntimeError("Cosmos returned an invalid image")
    frame.save("scene.png")
    return {"model": checkpoint.name, "seed": 42, "width": 448, "height": 256, "files": ["scene.png"]}


def runtime_version(spec):
    if "distribution" in spec:
        return version(spec["distribution"])
    if "versionModule" in spec:
        release = import_module(spec["versionModule"]).GetVersion()
        if not isinstance(release, str) or not release.strip():
            raise RuntimeError("The native runtime did not report a version")
        return release
    if "condaDistribution" in spec:
        name = spec["condaDistribution"]
        records = list((Path(sys.prefix) / "conda-meta").glob(f"{name}-*.json"))
        if len(records) == 1:
            metadata = json.loads(records[0].read_bytes())
            release = metadata.get("version")
            if metadata.get("name") == name and isinstance(release, str) and release:
                if release != spec["requiredVersion"]:
                    raise RuntimeError(f"{name} requires version {spec['requiredVersion']}")
                return release
        raise RuntimeError(f"Expected a Conda package record for {name} in the selected runtime")
    return spec["implementationVersion"]


if __name__ == "__main__":
    backend, device, *payload = sys.argv[1:]
    sys.argv[1:] = []
    spec = json.loads(Path(__file__).with_name("physical_ai_backends.json").read_bytes())[backend]
    release = runtime_version(spec)
    if device == "--probe":
        for module in spec["modules"]:
            import_module(module)
        sys.exit(0)
    if payload:
        native = runpy.run_path(str(Path(__file__).with_name(spec["input"]["worker"])))
        result = native["run_job"](backend, device, Path(payload[0]))
    else:
        result = globals()[spec["task"]](device)
    digests = {}
    for name in result["files"]:
        with Path(name).open("rb") as stream:
            digests[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    receipt = {"backend": backend, "device": device, "version": release,
               "metrics": result, "sha256": digests}
    Path("result.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n")

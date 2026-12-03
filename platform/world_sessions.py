"""Project-bound live physics workers and durable action journals."""

import hashlib
import json
import math
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import threading
import time
import uuid

from panai_rigid_scene import parse_joint_actions, parse_scene, scalar, vector
from panai_world_store import WorldConflict, checked, identifier, revision_id


PREFIX = b"PANAI_SESSION "
PHYSICS_OPTION = "--gazebo-mesh-json"
CAMERA_OPTION = "--gaussian-observation-json"
MAX_BATCHES = 256


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(encoded(data) + b"\n")
    os.replace(tmp, path)


class NativeWorker:
    def __init__(self, engine, work, request):
        self.process = subprocess.Popen(
            [engine, "physical-ai", "gazebo-mesh", "--gazebo-session-json", encoded(request).decode()],
            cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        self.buffer = b""
        os.set_blocking(self.process.stdin.fileno(), False)

    def read(self, timeout):
        end = time.monotonic() + timeout
        stream = self.process.stdout
        while time.monotonic() < end:
            if b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                if line.startswith(PREFIX):
                    result = json.loads(line[len(PREFIX):])
                    if "error" in result:
                        raise RuntimeError(result["error"])
                    return result
                continue
            if not select.select([stream], [], [], max(0, end - time.monotonic()))[0]:
                break
            chunk = os.read(stream.fileno(), 65536)
            if not chunk:
                raise RuntimeError("Native world session exited before responding")
            self.buffer += chunk
            if len(self.buffer) > 512 * 1024:
                raise RuntimeError("Native world response exceeds its byte limit")
        raise RuntimeError("Native world session did not respond before its deadline")

    def request(self, message, timeout=25):
        pending = memoryview(encoded(message) + b"\n")
        if len(pending) > 65536:
            raise ValueError("Native world command exceeds its byte limit")
        stream = self.process.stdin
        end = time.monotonic() + 5
        while pending:
            if not select.select([], [stream], [], max(0, end - time.monotonic()))[1]:
                raise RuntimeError("Native world session stopped accepting commands")
            pending = pending[os.write(stream.fileno(), pending):]
        return self.read(timeout)

    def terminate(self):
        try:
            if self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(self.process.pid, signal.SIGKILL)
                    self.process.wait(timeout=3)
        except ProcessLookupError:
            self.process.wait(timeout=3)
        finally:
            self.process.stdin.close()
            self.process.stdout.close()


class WorldSessions:
    def __init__(self, store, bind, receipt_path):
        self.store, self.bind, self.receipt_path = store, bind, receipt_path
        self.directory = store.root / "world-sessions"
        self.directory.mkdir(exist_ok=True)
        self.workers, self.locks = {}, {}
        self.guard = threading.Lock()

    def path(self, session_id):
        if not isinstance(session_id, str) or not re.fullmatch(r"[a-f0-9]{32}", session_id):
            raise ValueError("Invalid world session ID")
        return self.directory / (session_id + ".json")

    def lock_for(self, session_id):
        with self.guard:
            return self.locks.setdefault(session_id, threading.RLock())

    def record(self, session_id):
        return json.loads(self.path(session_id).read_bytes())

    def status(self, record):
        if record["status"] == "closed":
            return "closed"
        worker = self.workers.get(record["id"])
        return "active" if worker and worker.process.poll() is None else "interrupted"

    def summary(self, record):
        return {**{k: v for k, v in record.items() if k not in ("request", "identity", "initialSha256", "history", "nativeConfig")},
                "status": self.status(record), "frameCount": len(record["history"]),
                "frames": [{"step": item["step"], "artifact": item["artifact"], "sha256": item["frameSha256"]}
                           for item in record["history"]]}

    def get(self, session_id):
        return self.summary(self.record(session_id))

    def launch(self, session_id, work, native_request):
        with self.guard:
            for stale in [k for k, worker in self.workers.items() if worker.process.poll() is not None]:
                self.workers.pop(stale).terminate()
            if len(self.workers) >= 4:
                raise ValueError("Four native world sessions are already active")
            worker = NativeWorker(self.store.engine, work, native_request)
            self.workers[session_id] = worker
        try:
            return worker, worker.read(30)
        except Exception:
            self.disconnect(session_id)
            raise

    def disconnect(self, session_id):
        with self.guard:
            worker = self.workers.pop(session_id, None)
        if worker:
            worker.terminate()

    def create(self, body, key):
        checked(body, ("projectId", "worldRevision", "collision"), ("imuBodyId", "imuEverySteps", "camera", "usdScene"))
        if len(encoded(body)) > 65536:
            raise ValueError("World session input exceeds 64 KiB")
        if not self.store.solver_available("gazebo-mesh"):
            raise ValueError("The Gazebo mesh runtime is unavailable")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", key):
            raise ValueError("Provide an Idempotency-Key for the world session")
        project = identifier(body["projectId"])
        revision = revision_id(body["worldRevision"])
        session_id = uuid.uuid5(uuid.NAMESPACE_URL, f"panai:session:{project}:{key}").hex
        with self.lock_for(session_id):
            path = self.path(session_id)
            identity = digest(body)
            if path.exists():
                record = self.record(session_id)
                if record["identity"] != identity:
                    raise WorldConflict("This session key belongs to a different request")
                return self.summary(record)
            worlds = self.store.world_for(project)
            world = worlds.read(revision)["world"]
            collision = checked(body["collision"], ("schemaVersion", "assetId", "frameId", "meshFrameId",
                                "sourceFile", "sourceSha256", "meshToWorld", "modelId"), ("scene",))
            if ("scene" in collision) == ("usdScene" in body):
                raise ValueError("Supply exactly one inline rigid scene or OpenUSD physics scene")
            asset = identifier(collision["assetId"])
            self.bind({"solver": "gazebo-mesh", "assetId": asset}, [PHYSICS_OPTION, encoded(collision).decode()], world)
            usd_source, joints = None, []
            if "usdScene" in body:
                scene, usd_source, joints = self.import_scene(
                    worlds.project, world, asset, collision["frameId"], body["usdScene"])
                collision = {**collision, "scene": scene}
            else:
                scene = checked(collision["scene"], ("schemaVersion", "dtSeconds", "bodies"), ("gravityMps2", "ground"))
            _, _, _, _, bodies, _ = parse_scene({**scene, "steps": 1})
            if set(bodies) - {asset["id"] for asset in world["assets"]}:
                raise ValueError("Every session body must identify a world asset")
            if "imuBodyId" in body and identifier(body["imuBodyId"]) not in bodies:
                raise ValueError("The IMU must bind to a session body")
            if "imuEverySteps" in body and "imuBodyId" not in body:
                raise ValueError("An IMU sampling period requires an IMU body")
            imu_period = body.get("imuEverySteps", 1)
            if type(imu_period) is not int or not 1 <= imu_period <= 120:
                raise ValueError("Invalid IMU sampling period")
            native_request = {"collision": collision, "imuEverySteps": imu_period}
            if joints:
                native_request["joints"] = joints
            if "imuBodyId" in body:
                native_request["imuBodyId"] = body["imuBodyId"]
            if "camera" in body:
                camera = checked(body["camera"], ("everySteps", "observation"))
                period = camera["everySteps"]
                if type(period) is not int or not 1 <= period <= 12000 or not self.store.solver_available("gaussian-observation"):
                    raise ValueError("Invalid camera period or unavailable Gaussian renderer")
                observation = self.camera_request(body, asset, collision["frameId"])
                mount = observation["camera"].get("mountBodyId")
                if mount is not None and identifier(mount) not in bodies:
                    raise ValueError("The camera mount must identify a session body")
                self.bind({"solver": "gaussian-observation", "assetId": asset}, [CAMERA_OPTION, encoded(observation).decode()], world)
                native_request["cameraEverySteps"] = period
            if len(encoded(native_request)) > 65536:
                raise ValueError("World session input exceeds 64 KiB")
            _, ready = self.launch(session_id, worlds.project, native_request)
            try:
                record = {"schema": "panai.world-session.v1", "id": session_id, "projectId": project, "worldRevision": revision,
                          "solver": "gazebo-mesh", "status": "active", "recoveryMode": "verified-replay",
                          "request": {**body, "collision": collision}, "identity": identity,
                          "initialSha256": digest(ready["state"]),
                          "state": ready["state"], "stepSeconds": ready["stepSeconds"], "history": [], "startedAt": time.time(),
                          "geometry": ready["geometry"], "geometryArtifactDir": ready["artifactDir"],
                          "runtimeVersion": ready["runtimeVersion"], "maxSteps": ready["maxSteps"],
                          "nativeConfig": native_request}
                if usd_source is not None:
                    record["usdSource"] = usd_source
                if joints:
                    record["joints"] = joints
                save(path, record)
                return self.summary(record)
            except Exception:
                self.disconnect(session_id)
                raise

    @staticmethod
    def camera_request(body, asset, frame):
        observation = checked(body["camera"]["observation"], ("modelId", "sourceFile", "sourceSha256", "gaussianToWorld", "camera"))
        if not isinstance(observation["camera"], dict):
            raise ValueError("Expected a camera configuration object")
        return {**observation, "schemaVersion": 1, "assetId": asset, "frameId": frame}

    def import_scene(self, work, world, asset, frame, spec):
        checked(spec, ("modelId", "sourceFile", "sourceSha256", "dtSeconds"), ("ground",))
        if not self.store.solver_available("openusd-physics"):
            raise ValueError("The OpenUSD physics runtime is unavailable")
        request = {k: spec[k] for k in ("modelId", "sourceFile", "sourceSha256")}
        request.update(schemaVersion=1, assetId=asset, frameId=frame)
        args = ["--usd-physics-json", encoded(request).decode()]
        self.bind({"solver": "openusd-physics", "assetId": asset}, args, world)
        try:
            result = subprocess.run([self.store.engine, "physical-ai", "openusd-physics", *args],
                                    cwd=work, capture_output=True, text=True, timeout=40)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("OpenUSD physics description timed out") from error
        if result.returncode or not result.stdout.splitlines():
            raise ValueError("OpenUSD physics source could not be described")
        artifact = json.loads(result.stdout.splitlines()[-1])["artifact"]
        receipt_file = self.receipt_path(work, artifact)
        receipt = json.loads(receipt_file.read_bytes())
        descriptor = receipt_file.with_name("usd-physics-scene.json")
        if descriptor.resolve(strict=True) != descriptor:
            raise ValueError("USD scene descriptor must stay in its result directory")
        with descriptor.open("rb") as stream:
            data = stream.read(4194305)
        sha = hashlib.sha256(data).hexdigest()
        if (receipt["backend"] != "openusd-physics" or len(data) > 4194304
                or receipt["sha256"].get(descriptor.name) != sha):
            raise ValueError("OpenUSD physics descriptor does not match the source receipt")
        source = json.loads(data)
        if source["schema"] != "panai.usd-physics-scene.v1" or source["sourceSha256"] != spec["sourceSha256"]:
            raise ValueError("OpenUSD physics descriptor does not refer to the selected world model")
        if source["materials"]:
            raise ValueError("This Gazebo session does not support USD physics materials")
        if len(source["physicsScenes"]) != 1 or source["upAxis"] not in ("Y", "Z"):
            raise ValueError("Expected one OpenUSD physics scene with Y-up or Z-up coordinates")

        binding = {}
        for item in world.get("modelBindings", []):
            if item["kind"] == "usd-rigid-body" and item["modelId"] == spec["modelId"] and item["sourceSha256"] == spec["sourceSha256"]:
                if item["entityId"] in binding:
                    raise ValueError("A USD body has more than one PanAI asset binding")
                binding[item["entityId"]] = item["assetId"]

        y_up = source["upAxis"] == "Y"
        meters, kilograms = source["metersPerUnit"], source["kilogramsPerUnit"]
        scene = source["physicsScenes"][0]
        direction, magnitude = scene["gravityDirection"], scene["gravityMagnitude"]
        if (not isinstance(direction, list) or len(direction) != 3 or magnitude is None
                or not math.isfinite(magnitude) or magnitude < 0
                or set(scene["authored"]) - {"physics:gravityDirection", "physics:gravityMagnitude"}):
            raise ValueError("The Gazebo session requires explicitly bounded stage gravity without solver-specific overrides")
        if magnitude and direction != ([0, -1, 0] if y_up else [0, 0, -1]):
            raise ValueError("The Gazebo session supports gravity along the negative USD up axis")
        colliders = {item["path"]: item for item in source["colliders"]}
        if set(colliders) != {item["path"] for item in source["bodies"]}:
            raise ValueError("Use one collider on each USD rigid body, with static geometry in the PLY map")
        bodies = []
        for item in source["bodies"]:
            path = item["path"]
            authored = item["authored"]
            shape = colliders[path]
            if (shape.get("cubeSize", 0) <= 0 or shape["bodyPath"] != path or path not in binding
                    or authored.get("physics:kinematicEnabled", False) or not authored.get("physics:rigidBodyEnabled", True)
                    or not authored.get("physics:collisionEnabled", True) or item["relationships"]
                    or set(authored) - {"physics:mass", "physics:density", "physics:rigidBodyEnabled",
                                       "physics:kinematicEnabled", "physics:collisionEnabled"}):
                raise ValueError(f"Unsupported USD rigid body or missing world binding at {path}")
            matrix = item["transform"]
            if any(abs(matrix[row][col]) > 1e-8 for row in range(3) for col in range(3) if row != col):
                raise ValueError(f"This Gazebo scene requires axis-aligned USD boxes at {path}")
            size = [matrix[i][i] * meters * shape["cubeSize"] for i in range(3)]
            pos = [value * meters for value in matrix[3][:3]]
            if any(value <= 0 for value in size):
                raise ValueError(f"USD box dimensions must be positive at {path}")
            mass, density = authored.get("physics:mass"), authored.get("physics:density")
            if mass and mass > 0:
                density = mass * kilograms / math.prod(size)
            elif density and density > 0:
                density = density * kilograms / (meters ** 3)
            else:
                raise ValueError(f"USD collider requires explicit mass or density at {path}")
            if y_up:
                size = [size[0], size[2], size[1]]
                pos = [pos[0], -pos[2], pos[1]]
            bodies.append({"id": binding[path], "shape": "box", "positionM": pos, "sizeM": size, "densityKgM3": density})
        joints = self.import_joints(source, binding, {body["id"]: body["positionM"] for body in bodies})
        return {"schemaVersion": 1, "dtSeconds": spec["dtSeconds"], "ground": spec.get("ground", False),
                "gravityMps2": -magnitude * meters, "bodies": bodies}, {
                    "artifact": descriptor.relative_to(work).as_posix(), "sha256": sha,
                    "sourceSha256": spec["sourceSha256"]}, joints

    @staticmethod
    def import_joints(source, binding, positions):
        joints = source["joints"]
        if not joints:
            if source["articulationRoots"]:
                raise ValueError("An articulated USD scene needs executable joints")
            return []
        if len(joints) > 16 or len(source["articulationRoots"]) > 1 or len(positions) != len(binding):
            raise ValueError("Use one USD rigid-body tree with distinct asset bindings")

        def axis_to_world(values):
            x, y, z = values
            return (x, -z, y) if source["upAxis"] == "Y" else (x, y, z)

        def endpoint(relations, key):
            paths = relations.get(key, [])
            if len(paths) > 1 or (paths and paths[0] not in binding):
                raise ValueError("A USD joint endpoint must identify one bound rigid body")
            return binding[paths[0]] if paths else None

        result, parents = [], {}
        meters = source["metersPerUnit"]
        torque_unit = source["kilogramsPerUnit"] * meters * meters
        drive_prefix = "drive:angular:physics:"
        for item in joints:
            authored, relations, path = item["authored"], item["relationships"], item["path"]
            kind = {"PhysicsFixedJoint": "fixed", "PhysicsRevoluteJoint": "revolute"}.get(item["usdType"])
            allowed = {"physics:jointEnabled", "physics:localPos0", "physics:localPos1",
                       "physics:localRot0", "physics:localRot1"}
            if kind == "revolute":
                allowed |= {"physics:axis", "physics:lowerLimit", "physics:upperLimit"}
            driven = kind == "revolute" and item["schemas"] == ["PhysicsDriveAPI:angular"]
            if driven:
                allowed |= {drive_prefix + key for key in ("type", "stiffness", "damping", "maxForce",
                                                            "targetPosition", "targetVelocity")}
            if (kind is None or authored.get("physics:jointEnabled", True) is not True
                    or set(authored) - allowed or set(relations) - {"physics:body0", "physics:body1"}
                    or (item["schemas"] and not driven)):
                raise ValueError(f"Unsupported USD joint type, drive or property at {path}")
            parent, child = (endpoint(relations, key) for key in ("physics:body0", "physics:body1"))
            if child is None or child == parent or child in parents:
                raise ValueError(f"The USD joint needs a distinct child rigid body at {path}")
            anchors = []
            for index, body in enumerate((parent, child)):
                rotation = authored.get(f"physics:localRot{index}", [0, 0, 0, 1])
                if rotation not in ([0, 0, 0, 1], [0, 0, 0, -1]):
                    raise ValueError(f"Nonidentity USD joint frame rotation is unsupported at {path}")
                offset = vector(authored.get(f"physics:localPos{index}", [0, 0, 0]), -10000, 10000)
                local = tuple(v * meters for v in axis_to_world(offset))
                anchors.append(tuple(a + b for a, b in zip(positions.get(body, (0, 0, 0)), local)))
            if math.dist(*anchors) > 1e-6:
                raise ValueError(f"USD joint anchors must coincide at the initial pose at {path}")
            anchor = tuple(a - b for a, b in zip(anchors[1], positions[child]))
            joint = {"path": path, "type": kind, "parent": parent, "child": child, "anchorM": anchor}
            if kind == "revolute":
                axis = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}.get(authored.get("physics:axis", "X"))
                lower, upper = (scalar(authored.get(key), -360, 360) for key in ("physics:lowerLimit", "physics:upperLimit"))
                if axis is None or not lower <= 0 <= upper or upper <= lower:
                    raise ValueError(f"Invalid bounded USD revolute joint at {path}")
                joint.update(axis=axis_to_world(axis), lowerRad=math.radians(lower), upperRad=math.radians(upper))
                if driven:
                    if authored.get(drive_prefix + "type", "force") != "force":
                        raise ValueError(f"Only USD force-mode angular drives are supported at {path}")
                    stiffness = scalar(authored.get(drive_prefix + "stiffness", 0), 0, 1e9)
                    damping = scalar(authored.get(drive_prefix + "damping", 0), 0, 1e9)
                    target = scalar(authored.get(drive_prefix + "targetPosition", 0), lower, upper)
                    speed = scalar(authored.get(drive_prefix + "targetVelocity", 0), -360, 360)
                    maximum = scalar(authored.get(drive_prefix + "maxForce"), 0, 1e12)
                    per_rad = torque_unit * 180 / math.pi
                    joint["drive"] = {"stiffnessNmPerRad": scalar(stiffness * per_rad, 0, 1e8),
                                      "dampingNmSecondsPerRad": scalar(damping * per_rad, 0, 1e8),
                                      "maxTorqueNm": scalar(maximum * torque_unit, 0, 1e6),
                                      "targetPositionRad": math.radians(target), "targetVelocityRadS": math.radians(speed)}
            parents[child] = parent
            result.append(joint)
        roots = set(positions) - parents.keys()
        if len(roots) + sum(value is None for value in parents.values()) != 1:
            raise ValueError("A Gazebo articulation needs exactly one world or floating root")
        for body in parents:
            seen = set()
            while body in parents:
                if body in seen:
                    raise ValueError("Cyclic USD articulation is unsupported")
                seen.add(body)
                body = parents[body]
        return result

    def capture(self, work, record, state):
        geometry = record["geometry"]
        camera = self.camera_request(record["request"], geometry["assetId"], geometry["frameId"])
        camera["rigidObservation"] = {"path": record["geometryArtifactDir"] + "/collision-source.ply",
                                      "sha256": geometry["sourceSha256"], "meshToWorld": geometry["meshToWorld"],
                                      "worldState": {"schema": "panai.rigid-world-final-state.v1", "timeSeconds": state["timeSeconds"],
                                                     "bodies": [{"id": item["id"], "sizeM": item["sizeM"],
                                                                  "positionM": state["bodies"][item["id"]]["positionM"],
                                                                  "orientationXyzw": state["bodies"][item["id"]]["orientationXyzw"]}
                                                                 for item in record["request"]["collision"]["scene"]["bodies"]]}}
        result = subprocess.run([self.store.engine, "physical-ai", "gaussian-observation", CAMERA_OPTION, encoded(camera).decode()],
                                cwd=work, capture_output=True, text=True, timeout=100, check=True)
        artifact = json.loads(result.stdout.splitlines()[-1])["artifact"]
        receipt = json.loads(self.receipt_path(work, artifact).read_bytes())
        metrics = receipt["metrics"]
        if receipt["backend"] != "gaussian-observation" or metrics["simulationTimeSeconds"] != state["timeSeconds"]:
            raise ValueError("The renderer did not return the pinned simulation time")
        return {"artifact": artifact, "rgbSha256": receipt["sha256"][metrics["rgbFile"]],
                "depthSha256": receipt["sha256"][metrics["depthFile"]]}

    def step(self, session_id, body, key):
        self.record(session_id)
        checked(body, ("expectedStep", "steps", "actions"), ("jointActions",))
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", key):
            raise ValueError("Provide an Idempotency-Key for the world step")
        with self.lock_for(session_id):
            record = self.record(session_id)
            work = self.store.world_for(record["projectId"]).project
            identity, key_hash = digest(body), hashlib.sha256(key.encode()).hexdigest()
            old = next((entry for entry in record["history"] if entry["keySha256"] == key_hash), None)
            if old is not None:
                if old["requestSha256"] != identity:
                    raise WorldConflict("This step key belongs to a different request")
                data = (work / old["artifact"]).read_bytes()
                if hashlib.sha256(data).hexdigest() != old["frameSha256"]:
                    raise ValueError("Archived session frame changed")
                return json.loads(data)
            if self.status(record) != "active":
                raise WorldConflict("This world session is not active")
            start, count = record["state"]["step"], body["steps"]
            if type(body["expectedStep"]) is not int or body["expectedStep"] != start:
                raise WorldConflict("The native world step has changed")
            if type(count) is not int or not 1 <= count <= min(120, record["maxSteps"] - start):
                raise ValueError("Invalid step count or exhausted session budget")
            if len(record["history"]) >= MAX_BATCHES:
                raise ValueError("The native session action journal is full")
            period = record["nativeConfig"].get("cameraEverySteps", 0)
            if period and (start + count) // period - start // period > 8:
                raise ValueError("An interval can contain at most eight camera frames")
            command = {"steps": count, "actions": body["actions"]}
            parse_scene({**record["request"]["collision"]["scene"], **command})
            if record.get("joints") and body["actions"]:
                raise ValueError("Control an articulated session through its joints")
            if "jointActions" in body:
                revolute = {item["path"] for item in record.get("joints", [])
                            if item["type"] == "revolute" and "drive" not in item}
                parse_joint_actions(body["jointActions"], revolute, count)
                command["jointActions"] = body["jointActions"]
            if len(encoded(command)) >= 65536:
                raise ValueError("Native world command exceeds its byte limit")
            worker = self.workers[session_id]
            try:
                result = worker.request(command)
                state = result["state"]
                if state["step"] != start + count or state["timeSeconds"] != state["step"] * record["stepSeconds"]:
                    raise RuntimeError("Native world session returned an unexpected interval")
                frames = []
                for camera_state in result["cameraStates"]:
                    frame = {k: camera_state[k] for k in ("step", "timeSeconds")}
                    try:
                        frame.update(self.capture(work, record, camera_state), status="captured")
                    except (OSError, subprocess.SubprocessError, ValueError, IndexError, KeyError) as error:
                        frame.update(status="failed", error=f"Camera observation failed ({type(error).__name__})")
                    frames.append(frame)
                payload = {"sessionId": session_id, "worldRevision": record["worldRevision"], "startStep": start,
                           "state": state, "imu": result["imu"], "cameras": frames}
                relative = Path("artifacts") / "world-sessions" / session_id / f"{uuid.uuid4().hex}.json"
                directory = work / relative.parent
                directory.mkdir(parents=True, exist_ok=True)
                if directory.resolve(strict=True) != directory:
                    raise ValueError("Session frame directory must be inside the project")
                payload["artifact"] = relative.as_posix()
                save(work / relative, payload)
                frame_sha = hashlib.sha256((work / relative).read_bytes()).hexdigest()
                record["history"].append({"keySha256": key_hash, "requestSha256": identity, "command": command,
                                          "stateSha256": digest(state), "step": state["step"],
                                          "artifact": relative.as_posix(), "frameSha256": frame_sha})
                record["state"] = state
                save(self.path(session_id), record)
                return payload
            except Exception:
                self.disconnect(session_id)
                raise

    def restore(self, session_id):
        self.record(session_id)
        with self.lock_for(session_id):
            record = self.record(session_id)
            if self.status(record) == "closed":
                raise WorldConflict("A closed session cannot be restored")
            if self.status(record) == "active":
                return self.summary(record)
            work = self.store.world_for(record["projectId"]).project
            original = record["nativeConfig"]
            collision = {k: v for k, v in original["collision"].items() if k not in ("sourceFile", "sourceSha256")}
            collision["archivedMesh"] = {"path": record["geometryArtifactDir"] + "/collision-source.ply",
                                         "sha256": record["geometry"]["sourceSha256"]}
            worker, ready = self.launch(session_id, work, {**original, "collision": collision})
            try:
                if (ready["runtimeVersion"] != record["runtimeVersion"] or ready["stepSeconds"] != record["stepSeconds"]
                        or ready["geometry"] != record["geometry"] or digest(ready["state"]) != record["initialSha256"]):
                    raise ValueError("Session replay could not reproduce the initial world")
                for interval in record["history"]:
                    result = worker.request(interval["command"])
                    if digest(result["state"]) != interval["stateSha256"]:
                        raise ValueError(f"Session replay diverged at step {interval['step']}")
                return self.summary(record)
            except Exception:
                self.disconnect(session_id)
                raise

    def close(self, session_id):
        self.record(session_id)
        with self.lock_for(session_id):
            record = self.record(session_id)
            worker = self.workers.get(session_id)
            try:
                if worker and self.status(record) == "active":
                    worker.request({"close": True}, timeout=5)
            finally:
                self.disconnect(session_id)
                record["status"] = "closed"
                save(self.path(session_id), record)
            return self.summary(record)

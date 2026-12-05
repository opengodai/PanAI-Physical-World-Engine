"""Bounded rigid-body scene and state interchange for the native simulators."""
import json
import math
from pathlib import Path
import re
import runpy


def record(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise ValueError(f"Expected fields {', '.join(required)} with optional fields {', '.join(optional)}")
    return value


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate field: {key}")
        result[key] = value
    return result


def scalar(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Expected a number in [{low}, {high}]")
    return float(value)


def vector(values, low, high):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("Expected an XYZ array containing three numbers")
    return tuple(scalar(value, low, high) for value in values)


def load_scene(path, *, backend=None):
    return parse_scene(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object), backend=backend)


def parse_scene(world, *, backend=None):
    optional = ("gravityMps2", "ground", "actions")
    if backend in ("chrono", "drake"):
        optional += ("frictionCoefficient", "joints")
    record(world, ("schemaVersion", "dtSeconds", "steps", "bodies"), optional)
    if "frictionCoefficient" in world:
        scalar(world["frictionCoefficient"], 0, 2)
    if type(world["schemaVersion"]) is not int or world["schemaVersion"] != 1:
        raise ValueError("Expected world schemaVersion 1")
    steps = world["steps"]
    if type(steps) is not int or not 1 <= steps <= 600:
        raise ValueError("Expected steps in [1, 600]")
    minimum_dt = .00025 if backend in ("chrono", "drake") else .001
    dt = scalar(world["dtSeconds"], minimum_dt, .025)
    gravity = scalar(world.get("gravityMps2", -9.81), -100, 0)
    ground = world.get("ground", True)
    if type(ground) is not bool:
        raise ValueError("ground must be a boolean")
    bodies = {}
    if not isinstance(world["bodies"], list) or not 1 <= len(world["bodies"]) <= 16:
        raise ValueError("Expected 1 to 16 dynamic boxes")
    for body in world["bodies"]:
        record(body, ("id", "shape", "sizeM", "positionM"), ("densityKgM3",))
        name = body["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name) or name in bodies:
            raise ValueError("Expected unique alphanumeric body IDs")
        if body["shape"] != "box":
            raise ValueError("Only the box shape is supported")
        size = vector(body["sizeM"], 0.01, 10)
        position = vector(body["positionM"], -100, 100)
        if ground and position[2] < size[2] / 2:
            raise ValueError(f"{name} starts below the ground")
        density = scalar(body.get("densityKgM3", 1000), 1, 20000)
        bodies[name] = (size, position, density)
    actions = {}
    raw_actions = world.get("actions", [])
    if not isinstance(raw_actions, list) or len(raw_actions) > 1024:
        raise ValueError("Expected at most 1024 actions")
    for action in raw_actions:
        record(action, ("step", "body", "setVelocityMps"))
        step, name = action["step"], action["body"]
        if type(step) is not int or not 0 <= step < steps:
            raise ValueError("Action step is outside the simulation")
        if not isinstance(name, str) or name not in bodies:
            raise ValueError("Action references an unknown body")
        commands = actions.setdefault(step, {})
        if name in commands:
            raise ValueError("Only one velocity command per body and step is allowed")
        commands[name] = vector(action["setVelocityMps"], -25, 25)
    if "joints" in world:
        joints = parse_joint_layout(world["joints"], bodies)
        parents = {}
        for joint in joints:
            child = joint["child"]
            if child in parents or "drive" in joint:
                raise ValueError("Native batch supports passive trees with at most one parent per body")
            parents[child] = joint["parent"]
        if joints and actions:
            raise ValueError("Body velocity commands are unsupported in native articulated batches")
        for child in parents:
            seen = set()
            while child in parents:
                if child in seen:
                    raise ValueError("Cyclic native articulation is unsupported")
                seen.add(child)
                child = parents[child]
    return dt, steps, gravity, ground, bodies, actions


def parse_joint_layout(raw, bodies):
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError("Use at most 16 native articulation joints")
    paths = set()
    for item in raw:
        record(item, ("path", "type", "parent", "child", "anchorM"), ("axis", "lowerRad", "upperRad", "drive"))
        path, kind, parent, child = (item[key] for key in ("path", "type", "parent", "child"))
        if (not isinstance(path, str) or len(path) > 512 or not path.startswith("/") or path in paths
                or kind not in ("fixed", "revolute") or (parent is not None and parent not in bodies)
                or child not in bodies or child == parent):
            raise ValueError("Invalid native articulation joint")
        paths.add(path)
        vector(item["anchorM"], -10000, 10000)
        if kind == "fixed":
            if {"axis", "lowerRad", "upperRad", "drive"} & item.keys():
                raise ValueError("A fixed joint has no axis, limits or drive")
            continue
        axis = vector(item.get("axis"), -1, 1)
        lower, upper = (scalar(item.get(key), -math.tau, math.tau) for key in ("lowerRad", "upperRad"))
        if not math.isclose(math.hypot(*axis), 1.) or not lower <= 0 <= upper or upper <= lower:
            raise ValueError("Invalid native revolute limits or axis")
        if "drive" in item:
            drive = record(item["drive"], ("stiffnessNmPerRad", "dampingNmSecondsPerRad", "maxTorqueNm",
                                           "targetPositionRad", "targetVelocityRadS"))
            scalar(drive["stiffnessNmPerRad"], 0, 1e8)
            scalar(drive["dampingNmSecondsPerRad"], 0, 1e8)
            scalar(drive["maxTorqueNm"], 0, 1e6)
            scalar(drive["targetPositionRad"], lower, upper)
            scalar(drive["targetVelocityRadS"], -math.tau, math.tau)
    return raw


def import_usd_joints(source, binding, positions):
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
        raise ValueError("A rigid articulation needs exactly one world or floating root")
    for body in parents:
        seen = set()
        while body in parents:
            if body in seen:
                raise ValueError("Cyclic USD articulation is unsupported")
            seen.add(body)
            body = parents[body]
    return result


def parse_joint_actions(raw, joints, steps):
    if not isinstance(raw, list) or len(raw) > 1024:
        raise ValueError("Expected at most 1024 joint velocity actions")
    commands = {}
    for action in raw:
        record(action, ("step", "jointPath", "velocityRadS"))
        step, path = action["step"], action["jointPath"]
        if type(step) is not int or not 0 <= step < steps or not isinstance(path, str) or path not in joints:
            raise ValueError("Joint action must identify a revolute joint and a step in this interval")
        at_step = commands.setdefault(step, {})
        if path in at_step:
            raise ValueError("Only one velocity command per joint and step is allowed")
        at_step[path] = scalar(action["velocityRadS"], -5, 5)
    return commands


def body_state(position, orientation, linear, angular):
    values = [list(map(float, segment)) for segment in (position, orientation, linear, angular)]
    if not all(math.isfinite(number) for segment in values for number in segment):
        raise RuntimeError("Native backend returned a nonfinite body state")
    return dict(zip(("positionM", "orientationXyzw", "linearVelocityMps", "angularVelocityRadS"), values))


def newton_boxes(builder, bodies, newton, wp):
    indices = {}
    for name, (size, position, density) in bodies.items():
        index = builder.add_body(xform=wp.transform(wp.vec3(*position), wp.quat_identity()), label=name)
        builder.add_shape_box(index, hx=size[0]/2, hy=size[1]/2, hz=size[2]/2,
                              cfg=newton.ModelBuilder.ShapeConfig(density=density))
        indices[name] = index
    return indices


def newton_frames(device, dt, steps, gravity, ground, bodies, actions):
    import newton
    import warp as wp

    builder = newton.ModelBuilder(gravity=(0, 0, gravity))
    if ground:
        builder.add_ground_plane()
    indices = newton_boxes(builder, bodies, newton, wp)
    model = builder.finalize(device=device)
    state, next_state = model.state(), model.state()
    solver, control = newton.solvers.SolverXPBD(model), model.control()
    collision = newton.CollisionPipeline(model)
    contacts = collision.contacts()
    for step in range(steps + 1):
        poses, velocities = state.body_q.numpy(), state.body_qd.numpy()
        yield {name: body_state(poses[index, :3], poses[index, 3:], velocities[index, :3], velocities[index, 3:])
               for name, index in indices.items()}
        if step == steps:
            break
        if step in actions:
            for name, velocity in actions[step].items():
                velocities[indices[name], :3] = velocity
            state.body_qd.assign(velocities)
        state.clear_forces()
        collision.collide(state, contacts)
        solver.step(state, next_state, control, contacts, dt)
        state, next_state = next_state, state


def genesis_frames(device, dt, steps, gravity, ground, bodies, actions):
    import genesis as gs

    gs.init(backend=gs.cpu if device == "cpu" else gs.cuda, logging_level="warning")
    scene = gs.Scene(sim_options=gs.options.SimOptions(dt=dt, gravity=(0, 0, gravity)), show_viewer=False)
    if ground:
        scene.add_entity(gs.morphs.Plane())
    entities = {name: scene.add_entity(gs.morphs.Box(pos=position, size=size),
                                       material=gs.materials.Rigid(rho=density))
                for name, (size, position, density) in bodies.items()}
    scene.build()
    for step in range(steps + 1):
        frame = {}
        for name, entity in entities.items():
            w, x, y, z = entity.get_quat().detach().cpu().tolist()
            frame[name] = body_state(entity.get_pos().detach().cpu().tolist(), (x, y, z, w),
                                     entity.get_vel().detach().cpu().tolist(), entity.get_ang().detach().cpu().tolist())
        yield frame
        if step == steps:
            break
        for name, velocity in actions.get(step, {}).items():
            entities[name].set_dofs_velocity(velocity, dofs_idx_local=[0, 1, 2])
        scene.step()


def drake_frames(_device, dt, steps, gravity, ground, bodies, actions, *, friction_coefficient=None, model_readback=None, ground_slope_rad=0., joints=(), joint_readback=None):
    from pydrake.geometry import AddContactMaterial, Box, HalfSpace, ProximityProperties
    from pydrake.math import RigidTransform, RotationMatrix
    from pydrake.multibody.math import SpatialVelocity
    from pydrake.multibody.plant import AddMultibodyPlantSceneGraph, CoulombFriction, DiscreteContactApproximation
    from pydrake.multibody.tree import FixedOffsetFrame, RevoluteJoint, SpatialInertia, WeldJoint
    from pydrake.systems.analysis import Simulator
    from pydrake.systems.framework import DiagramBuilder

    builder = DiagramBuilder()
    plant, scene_graph = AddMultibodyPlantSceneGraph(builder, time_step=dt)
    plant.set_discrete_contact_approximation(DiscreteContactApproximation.kSap)
    plant.mutable_gravity_field().set_gravity_vector((0., 0., gravity))
    friction = (CoulombFriction(.6, .5) if friction_coefficient is None
                else CoulombFriction(friction_coefficient, friction_coefficient))
    # Declare the compliant point-contact law explicitly. Drake runtime defaults
    # are too soft for the bounded rigid box acceptance cases.
    contact = ProximityProperties()
    AddContactMaterial(properties=contact, dissipation=1.0, point_stiffness=1e6, friction=friction)
    slope = RotationMatrix.MakeYRotation(-ground_slope_rad)
    if ground:
        plant.RegisterCollisionGeometry(plant.world_body(), RigidTransform(slope, [0., 0., 0.]), HalfSpace(), "ground", contact)
    model = {}
    for name, (size, _, density) in bodies.items():
        inertia = SpatialInertia.SolidBoxWithDensity(density, *size)
        rigid = plant.AddRigidBody(name, inertia)
        plant.RegisterCollisionGeometry(rigid, RigidTransform(), Box(*size), name + "-shape", contact)
        model[name] = rigid
    native_joints = {}
    constrained = set()
    for index, spec in enumerate(joints):
        parent = plant.world_body() if spec["parent"] is None else model[spec["parent"]]
        child = model[spec["child"]]
        child_position = bodies[spec["child"]][1]
        parent_position = (0., 0., 0.) if spec["parent"] is None else bodies[spec["parent"]][1]
        anchor = [a+b for a,b in zip(child_position,spec["anchorM"])]
        local_parent = [a-b for a,b in zip(anchor,parent_position)]
        name = f"joint-{index}"
        parent_frame = plant.AddFrame(FixedOffsetFrame(name+"-parent",parent.body_frame(),RigidTransform(local_parent)))
        child_frame = plant.AddFrame(FixedOffsetFrame(name+"-child",child.body_frame(),RigidTransform(spec["anchorM"])))
        joint = (WeldJoint(name,parent_frame,child_frame,RigidTransform()) if spec["type"]=="fixed"
                 else RevoluteJoint(name,parent_frame,child_frame,spec["axis"],spec["lowerRad"],spec["upperRad"]))
        native_joints[spec["path"]] = plant.AddJoint(joint)
        constrained.add(spec["child"])
    plant.Finalize()
    if joint_readback is not None:
        for path, joint in native_joints.items():
            result = {"type": "revolute" if isinstance(joint, RevoluteJoint) else "fixed"}
            if isinstance(joint, RevoluteJoint):
                result.update(axis=joint.revolute_axis().tolist(),lowerRad=joint.position_lower_limit(),
                              upperRad=joint.position_upper_limit())
            joint_readback[path] = result
    if model_readback is not None:
        for name, rigid in model.items():
            mass = rigid.default_mass()
            inertia = rigid.default_spatial_inertia().CalcRotationalInertia().CopyToFullMatrix3()
            geometry_id, = plant.GetCollisionGeometriesForBody(rigid)
            inspector = scene_graph.model_inspector()
            geometry = inspector.GetShape(geometry_id)
            material = inspector.GetProximityProperties(geometry_id).GetProperty("material", "coulomb_friction")
            model_readback[name] = {"massKg": float(mass),
                                    "sizeM": [float(x) for x in geometry.size()],
                                    "inertiaKgM2": [float(inertia[i, i]) for i in range(3)],
                                    "staticFriction": material.static_friction(),
                                    "dynamicFriction": material.dynamic_friction()}
    simulator = Simulator(builder.Build())
    context = plant.GetMyMutableContextFromRoot(simulator.get_mutable_context())
    for name, rigid in model.items():
        if name not in constrained:
            plant.SetFreeBodyPose(context, rigid, RigidTransform(slope, slope @ bodies[name][1]))
    simulator.Initialize()
    for step in range(steps + 1):
        frame = {}
        for name, rigid in model.items():
            pose = plant.EvalBodyPoseInWorld(context, rigid)
            speed = plant.EvalBodySpatialVelocityInWorld(context, rigid)
            w, x, y, z = pose.rotation().ToQuaternion().wxyz()
            frame[name] = body_state(pose.translation(), (x, y, z, w), speed.translational(), speed.rotational())
        yield frame
        if step == steps:
            break
        for name, velocity in actions.get(step, {}).items():
            rigid = model[name]
            angular = plant.EvalBodySpatialVelocityInWorld(context, rigid).rotational()
            plant.SetFreeBodySpatialVelocity(context, rigid, SpatialVelocity(w=angular, v=velocity))
        simulator.AdvanceTo((step + 1) * dt)


def chrono_frames(_device, dt, steps, gravity, ground, bodies, actions, *, friction_coefficient=None, model_readback=None, ground_slope_rad=0., joints=(), joint_readback=None):
    import pychrono.core as chrono

    system = chrono.ChSystemNSC()
    system.SetGravitationalAcceleration(chrono.ChVector3d(0, 0, gravity))
    system.SetCollisionSystemType(chrono.ChCollisionSystem.Type_BULLET)
    # The scene admits boxes as small as 10 mm.
    chrono.ChCollisionModel.SetDefaultSuggestedEnvelope(0.0001)
    chrono.ChCollisionModel.SetDefaultSuggestedMargin(0.0001)
    material = chrono.ChContactMaterialNSC()
    material.SetFriction(0.5 if friction_coefficient is None else friction_coefficient)
    material.SetRestitution(0)

    slope = chrono.QuatFromAngleY(-ground_slope_rad)
    if ground:
        # The top surface is z=0, with room for the bounded scene and its actions.
        floor = chrono.ChBodyEasyBox(4096, 4096, 1, 1000, False, True, material)
        floor.SetPos(slope.Rotate(chrono.ChVector3d(0, 0, -0.5)))
        floor.SetRot(slope)
        floor.SetFixed(True)
        system.Add(floor)

    model = {}
    for name, (size, position, density) in bodies.items():
        rigid = chrono.ChBodyEasyBox(*size, density, False, True, material)
        rigid.SetPos(slope.Rotate(chrono.ChVector3d(*position)))
        rigid.SetRot(slope)
        system.Add(rigid)
        model[name] = rigid

    world_anchor = None
    if any(spec["parent"] is None for spec in joints):
        world_anchor = chrono.ChBody()
        world_anchor.SetFixed(True)
        system.Add(world_anchor)
    for spec in joints:
        parent = world_anchor if spec["parent"] is None else model[spec["parent"]]
        child = model[spec["child"]]
        position = bodies[spec["child"]][1]
        anchor = chrono.ChVector3d(*(a+b for a,b in zip(position,spec["anchorM"])))
        revolute = spec["type"] == "revolute"
        orientation = (chrono.QuatFromVec2Vec(chrono.ChVector3d(0,0,1),chrono.ChVector3d(*spec["axis"]))
                       if revolute else chrono.QUNIT)
        joint = chrono.ChLinkLockRevolute() if revolute else chrono.ChLinkLockLock()
        joint.Initialize(child,parent,chrono.ChFramed(anchor,orientation))
        system.AddLink(joint)
        result = {"type":spec["type"]}
        if revolute:
            limit = joint.LimitRz()
            limit.SetActive(True)
            limit.SetMin(spec["lowerRad"])
            limit.SetMax(spec["upperRad"])
            axis = joint.GetFrame2Abs().GetRot().Rotate(chrono.ChVector3d(0,0,1))
            result.update(axis=[axis.x,axis.y,axis.z],lowerRad=limit.GetMin(),upperRad=limit.GetMax())
        if joint_readback is not None:
            joint_readback[spec["path"]] = result
    if model_readback is not None:
        for name, rigid in model.items():
            inertia = rigid.GetInertiaXX()
            shape = rigid.GetCollisionModel().GetShapeInstance(0).shape
            size = chrono.CastToChCollisionShapeBox(shape).GetLengths()
            shape_material = shape.GetMaterial()
            model_readback[name] = {"massKg": rigid.GetMass(),
                                    "sizeM": [size.x, size.y, size.z],
                                    "inertiaKgM2": [inertia.x, inertia.y, inertia.z],
                                    "staticFriction": shape_material.GetStaticFriction(),
                                    "dynamicFriction": shape_material.GetSlidingFriction()}
    def xyz(value):
        return value.x, value.y, value.z

    for step in range(steps + 1):
        frame = {}
        for name, rigid in model.items():
            rotation = rigid.GetRot()
            frame[name] = body_state(xyz(rigid.GetPos()), (rotation.e1, rotation.e2, rotation.e3, rotation.e0),
                                     xyz(rigid.GetPosDt()), xyz(rigid.GetAngVelParent()))
        yield frame
        if step == steps:
            break
        for name, velocity in actions.get(step, {}).items():
            model[name].SetPosDt(chrono.ChVector3d(*velocity))
        system.DoStepDynamics(dt)
        if not math.isclose(system.GetChTime(), (step + 1) * dt, rel_tol=1e-10, abs_tol=1e-12):
            raise RuntimeError("Chrono did not advance the world clock")


def run_job(backend, device, path):
    source = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    scene = parse_scene(source, backend=backend)
    files = [path.name]
    native, joints = {}, {}
    if backend == "gazebo":
        native = runpy.run_path(str(Path(__file__).with_name("physical_ai_gazebo_world.py")))
        frames = native["frames"](*scene, body_state)
        files.append("gazebo-scene.sdf")
    else:
        solver = {"newton": newton_frames, "genesis-world": genesis_frames,
                  "drake": drake_frames, "chrono": chrono_frames}[backend]
        options = {}
        if backend in ("chrono", "drake"):
            options = {"friction_coefficient": source.get("frictionCoefficient"),
                       "model_readback": native, "joints": source.get("joints", ()),
                       "joint_readback": joints}
        frames = solver(device, *scene, **options)
    receipt = archive_world(scene, frames, files)
    if native:
        receipt["nativeBodies"] = native
    if joints:
        receipt["nativeJoints"] = joints
    return receipt


def archive_world(scene, frames, files):
    dt, steps, _, _, bodies, actions = scene
    trace = Path("world-state.jsonl")
    with trace.open("x", encoding="utf-8") as stream:
        for step, frame in enumerate(frames):
            stream.write(json.dumps({"step": step, "timeSeconds": step * dt, "bodies": frame},
                                    separators=(",", ":"), allow_nan=False) + "\n")
    final = "world-final-state.json"
    with Path(final).open("x", encoding="utf-8") as stream:
        json.dump({"schema": "panai.rigid-world-final-state.v1", "timeSeconds": steps * dt,
                   "bodies": [{"id": name, "sizeM": bodies[name][0], "positionM": state["positionM"],
                               "orientationXyzw": state["orientationXyzw"]} for name, state in frame.items()]},
                  stream, separators=(",", ":"), allow_nan=False)
    return {"schemaVersion": 1, "steps": steps, "dtSeconds": dt, "bodyCount": len(bodies),
            "actionCount": sum(map(len, actions.values())), "finalBodies": frame,
            "files": [*files, trace.name, final]}

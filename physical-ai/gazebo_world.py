"""Advance bounded PanAI rigid scenes through the native Gazebo Sim server."""

import math
import os
from pathlib import Path
import threading
import uuid
from xml.sax.saxutils import escape


def box_link(name, size, density, imu, position=None):
    x, y, z = size
    dimensions = " ".join(str(v) for v in size)
    pose = "" if position is None else f'<pose>{" ".join(map(str, position))} 0 0 0</pose>'
    if density is not None:
        mass = density * x * y * z
        a, b, c = (mass * (u*u + v*v) / 12 for u, v in ((y, z), (x, z), (x, y)))
        properties = (f"<inertial><mass>{mass}</mass><inertia><ixx>{a}</ixx><iyy>{b}</iyy>"
                      f"<izz>{c}</izz></inertia></inertial>")
    else:
        properties = ""
    sensor = ('<sensor name="imu" type="imu"><always_on>true</always_on>'
              '<update_rate>0</update_rate><topic>/panai/imu</topic></sensor>') if imu else ""
    return (f'<link name="{name}">{pose}{properties}<collision name="box"><geometry><box>'
            f'<size>{dimensions}</size></box></geometry></collision>{sensor}</link>')


def box_xml(name, size, position, density=None, imu=False):
    static = "true" if density is None else "false"
    pose = " ".join(map(str, position))
    return (f'<model name="{name}"><static>{static}</static><pose>{pose} 0 0 0</pose>'
            f'{box_link("body", size, density, imu)}</model>')


def articulated_xml(bodies, links, joints, names, imu_body):
    elements = [box_link(links[body], size, density, imu_body == body, position)
                for body, (size, position, density) in bodies.items()]
    for joint in joints:
        parent = links[joint["parent"]] if joint["parent"] is not None else "world"
        child = links[joint["child"]]
        pose = " ".join(map(str, joint["anchorM"]))
        axis = ""
        if joint["type"] == "revolute":
            xyz = " ".join(map(str, joint["axis"]))
            axis = (f'<axis><xyz>{xyz}</xyz><limit><lower>{joint["lowerRad"]}</lower>'
                    f'<upper>{joint["upperRad"]}</upper></limit></axis>')
        elements.append(f'<joint name="{names[joint["path"]]}" type="{joint["type"]}">'
                        f'<parent>{parent}</parent><child>{child}</child><pose>{pose} 0 0 0</pose>{axis}</joint>')
    return '<model name="panai_articulation">' + "".join(elements) + '</model>'


def open_scene(dt, gravity, ground, bodies, body_state, imu_body=None, imu_samples=None, collision_mesh=None,
               joints=(), joint_samples=None):
    os.environ.update(GZ_IP="127.0.0.1", GZ_PARTITION="panai-" + uuid.uuid4().hex)
    os.environ.pop("GZ_RELAY", None)
    from gz.math import Vector3d
    from gz.sim import Joint, Link, Model, TestFixture, World, world_entity

    names = {body: f"body_{index}" for index, body in enumerate(bodies)}
    joint_names = {joint["path"]: f"joint_{index}" for index, joint in enumerate(joints)}
    if joints:
        models = [articulated_xml(bodies, names, joints, joint_names, imu_body)]
    else:
        models = [box_xml(names[body], size, position, density, imu=body == imu_body)
                  for body, (size, position, density) in bodies.items()]
    if ground:
        models.append(box_xml("ground", (4096, 4096, 1), (0, 0, -.5)))
    if collision_mesh is not None:
        mesh_path, position, orientation = collision_mesh
        pose = " ".join(map(str, (*position, *orientation)))
        uri = escape(Path(mesh_path).resolve().as_uri())
        models.append(f'<model name="world_collision_mesh"><static>true</static>'
                      f'<pose rotation_format="quat_xyzw">{pose}</pose><link name="surface">'
                      f'<collision name="mesh"><geometry><mesh><uri>{uri}</uri></mesh></geometry>'
                      f'</collision></link></model>')
    plugin = '<plugin filename="gz-sim-imu-system" name="gz::sim::systems::Imu"/>' if imu_body else ""
    playback_rate = 0.25 if imu_body else 0
    path = Path("gazebo-scene.sdf").resolve()
    path.write_text(
        f"""<sdf version="1.10"><world name="panai">
          <physics name="fixed" type="dart"><max_step_size>{dt}</max_step_size><real_time_factor>{playback_rate}</real_time_factor></physics>
          <gravity>0 0 {gravity}</gravity>
          <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
          {plugin}
          {"".join(models)}
        </world></sdf>""", encoding="utf-8")
    initial = {name: body_state(position, (0, 0, 0, 1), (0, 0, 0), (0, 0, 0))
               for name, (_, position, _) in bodies.items()}
    fixture = TestFixture(str(path))
    links, samples, errors = {}, [], []
    native_joints, targets = {}, {}
    drives_config = {joint["path"]: joint["drive"] for joint in joints if "drive" in joint}
    joint_readings = {name: {"positionRad": 0., "velocityRadS": 0.} for name in drives_config}
    step = target_step = first_step = 0
    actions, refresh_velocity_steps, joint_actions = {}, (), {}
    sensor_signal = threading.Condition()
    transport = None
    if imu_body is not None:
        from gz.msgs.imu_pb2 import IMU
        from gz.transport import Node

        def receive(message):
            stamp = message.header.stamp
            q, w, a = message.orientation, message.angular_velocity, message.linear_acceleration
            with sensor_signal:
                if len(imu_samples) <= target_step + 1:
                    imu_samples.append((stamp.sec * 1_000_000_000 + stamp.nsec,
                                        (q.x, q.y, q.z, q.w), (w.x, w.y, w.z), (a.x, a.y, a.z)))
                sensor_signal.notify_all()

        transport = Node()
        if transport.subscribe(IMU, "/panai/imu", receive) is False:
            raise RuntimeError("Gazebo could not subscribe to its native IMU")

    def before(info, ecm):
        if errors or info.paused:
            return
        try:
            if not links:
                world = World(world_entity(ecm))
                if collision_mesh is not None:
                    collider = Model(world.model_by_name(ecm, "world_collision_mesh"))
                    if not Link(collider.canonical_link(ecm)).valid(ecm):
                        raise RuntimeError("Gazebo did not create the static collision mesh link")
                articulation = Model(world.model_by_name(ecm, "panai_articulation")) if joints else None
                for body, name in names.items():
                    entity = (articulation.link_by_name(ecm, name) if articulation else
                              Model(world.model_by_name(ecm, name)).canonical_link(ecm))
                    link = Link(entity)
                    if not link.valid(ecm):
                        raise RuntimeError(f"Gazebo did not create the link for {body}")
                    link.enable_velocity_checks(ecm)
                    links[body] = link
                for spec in joints:
                    path = spec["path"]
                    joint = Joint(articulation.joint_by_name(ecm, joint_names[path]))
                    if not joint.valid(ecm):
                        raise RuntimeError(f"Gazebo did not create the joint at {path}")
                    if spec["type"] == "revolute":
                        joint.enable_position_check(ecm)
                        joint.enable_velocity_check(ecm)
                        native_joints[path] = joint
            interval_step = step - first_step
            targets.update(joint_actions.get(interval_step, {}))
            for path, velocity in targets.items():
                native_joints[path].set_velocity(ecm, [velocity])
            for path, drive in drives_config.items():
                reading = joint_readings[path]
                torque = (drive["stiffnessNmPerRad"] * (drive["targetPositionRad"] - reading["positionRad"])
                          + drive["dampingNmSecondsPerRad"] * (drive["targetVelocityRadS"] - reading["velocityRadS"]))
                cap = drive["maxTorqueNm"]
                native_joints[path].set_force(ecm, [max(-cap, min(cap, torque))])
            for name, speed in actions.get(interval_step, {}).items():
                link = links[name]
                rotation = link.world_pose(ecm).rot()
                link.set_linear_velocity(ecm, rotation.rotate_vector_reverse(Vector3d(*speed)))
                if interval_step in refresh_velocity_steps and not any(speed):
                    # Gazebo can keep the previous telemetry when a link's pose stops changing.
                    link.enable_velocity_checks(ecm, False)
                    link.enable_velocity_checks(ecm)
        except Exception as error:
            errors.append(str(error))

    def after(info, ecm):
        nonlocal step
        if errors or info.paused:
            return
        try:
            if not math.isclose(info.sim_time.total_seconds(), (step + 1) * dt, rel_tol=1e-8, abs_tol=1e-6):
                raise RuntimeError("Gazebo simulation clock does not match the requested step")
            frame = {}
            for body, link in links.items():
                pose = link.world_pose(ecm)
                linear, angular = link.world_linear_velocity(ecm), link.world_angular_velocity(ecm)
                if pose is None or linear is None or angular is None:
                    raise RuntimeError("Gazebo did not provide a complete link state")
                p, q = pose.pos(), pose.rot()
                frame[body] = body_state((p.x(), p.y(), p.z()), (q.x(), q.y(), q.z(), q.w()),
                                         (linear.x(), linear.y(), linear.z()), (angular.x(), angular.y(), angular.z()))
            samples.append(frame)
            if joint_samples is not None:
                readings = {}
                for path, joint in native_joints.items():
                    position, velocity = joint.position(ecm), joint.velocity(ecm)
                    if (position is None or velocity is None or len(position) != 1 or len(velocity) != 1
                            or not all(math.isfinite(value) for value in (*position, *velocity))):
                        raise RuntimeError(f"Gazebo did not provide finite revolute state for {path}")
                    readings[path] = {"positionRad": position[0], "velocityRadS": velocity[0]}
                joint_samples.append(readings)
                joint_readings.update(readings)
            step += 1
        except Exception as error:
            errors.append(str(error))

    fixture.on_pre_update(before)
    fixture.on_post_update(after)
    fixture.finalize()

    def advance(steps, commands, refresh=(), drives=None):
        nonlocal target_step, first_step, actions, samples, refresh_velocity_steps, joint_actions
        first_step, target_step = step, step + steps
        actions, refresh_velocity_steps, samples = commands, refresh, []
        joint_actions = drives or {}
        if joint_samples is not None:
            joint_samples.clear()
        if not fixture.server().run(True, steps, False) or errors or len(samples) != steps:
            raise RuntimeError(errors[0] if errors else "Gazebo did not finish every requested step")
        if transport is not None:
            with sensor_signal:
                sensor_signal.wait_for(lambda: bool(imu_samples) and imu_samples[-1][0] >=
                                      round((target_step - 1) * dt * 1_000_000_000), timeout=2.)
        return samples

    def close():
        if transport is not None:
            transport.unsubscribe("/panai/imu")

    return initial, advance, close


def frames(dt, steps, gravity, ground, bodies, actions, body_state, imu_body=None, imu_samples=None, collision_mesh=None,
           refresh_velocity_steps=()):
    initial, advance, close = open_scene(dt, gravity, ground, bodies, body_state, imu_body, imu_samples, collision_mesh)
    try:
        return [initial, *advance(steps, actions, refresh_velocity_steps)]
    finally:
        close()

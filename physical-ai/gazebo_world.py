"""Advance bounded PanAI rigid scenes through the native Gazebo Sim server."""

import math
import os
from pathlib import Path
import uuid


def box_xml(name, size, position, density=None):
    x, y, z = size
    dimensions = " ".join(str(v) for v in size)
    pose = " ".join(str(v) for v in position)
    if density is not None:
        mass = density * x * y * z
        a, b, c = (mass * (u*u + v*v) / 12 for u, v in ((y, z), (x, z), (x, y)))
        properties = (f"<inertial><mass>{mass}</mass><inertia><ixx>{a}</ixx><iyy>{b}</iyy>"
                      f"<izz>{c}</izz></inertia></inertial>")
    else:
        properties = ""
    static = "true" if density is None else "false"
    return (f'<model name="{name}"><static>{static}</static><pose>{pose} 0 0 0</pose>'
            f'<link name="body">{properties}<collision name="box"><geometry><box>'
            f'<size>{dimensions}</size></box></geometry></collision></link></model>')


def frames(dt, steps, gravity, ground, bodies, actions, body_state):
    os.environ.update(GZ_IP="127.0.0.1", GZ_PARTITION="panai-" + uuid.uuid4().hex)
    os.environ.pop("GZ_RELAY", None)
    from gz.math import Vector3d
    from gz.sim import Link, Model, TestFixture, World, world_entity

    names = {body: f"body_{index}" for index, body in enumerate(bodies)}
    models = [box_xml(names[body], size, position, density)
              for body, (size, position, density) in bodies.items()]
    if ground:
        models.append(box_xml("ground", (4096, 4096, 1), (0, 0, -.5)))
    path = Path("gazebo-scene.sdf").resolve()
    path.write_text(
        f"""<sdf version="1.10"><world name="panai">
          <physics name="fixed" type="dart"><max_step_size>{dt}</max_step_size><real_time_factor>0</real_time_factor></physics>
          <gravity>0 0 {gravity}</gravity>
          <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
          {"".join(models)}
        </world></sdf>""", encoding="utf-8")
    initial = {name: body_state(position, (0, 0, 0, 1), (0, 0, 0), (0, 0, 0))
               for name, (_, position, _) in bodies.items()}
    fixture = TestFixture(str(path))
    links, samples, errors = {}, [initial], []

    def before(_info, ecm):
        if errors:
            return
        try:
            if not links:
                world = World(world_entity(ecm))
                for body, model in names.items():
                    entity = world.model_by_name(ecm, model)
                    link = Link(Model(entity).canonical_link(ecm))
                    if not link.valid(ecm):
                        raise RuntimeError(f"Gazebo did not create the link for {body}")
                    link.enable_velocity_checks(ecm)
                    links[body] = link
            for name, speed in actions.get(len(samples) - 1, {}).items():
                link = links[name]
                rotation = link.world_pose(ecm).rot()
                link.set_linear_velocity(ecm, rotation.rotate_vector_reverse(Vector3d(*speed)))
        except Exception as error:
            errors.append(str(error))

    def after(info, ecm):
        if errors:
            return
        try:
            if not math.isclose(info.sim_time.total_seconds(), len(samples) * dt, rel_tol=1e-8, abs_tol=1e-6):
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
        except Exception as error:
            errors.append(str(error))

    fixture.on_pre_update(before)
    fixture.on_post_update(after)
    fixture.finalize()
    server = fixture.server()
    if not server.run(True, steps, False) or errors or len(samples) != steps + 1:
        raise RuntimeError(errors[0] if errors else "Gazebo did not finish every requested step")
    return samples

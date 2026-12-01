"""Drive two preCICE 3.5 participants with PanAI's work-conjugate interface data."""

import ctypes as c
import math
import multiprocessing
import os
from pathlib import Path
import resource
import sys
import time


PARTICIPANTS = (("Fluid", "Force", "Displacement"), ("Solid", "Displacement", "Force"))


def library():
    path = Path(os.environ.get("PANAI_PRECICE_LIBRARY", ""))
    if not path.is_absolute() or not path.is_file():
        raise ValueError("Set PANAI_PRECICE_LIBRARY to the absolute preCICE 3.5 C binding library")
    return path.resolve(strict=True)


def functions(path):
    native = c.CDLL(str(path))
    name, count, scalar = c.c_char_p, c.c_int, c.c_double
    ids, values = c.POINTER(count), c.POINTER(scalar)
    signatures = {
        "getVersionInformation": (name,),
        "createParticipant": (None, name, name, count, count),
        "setMeshVertices": (None, name, count, values, ids),
        "requiresInitialData": (count,),
        "initialize": (None,),
        "requiresWritingCheckpoint": (count,),
        "getMaxTimeStepSize": (scalar,),
        "readData": (None, name, name, count, ids, scalar, values),
        "writeData": (None, name, name, count, ids, values),
        "advance": (None, scalar),
        "isTimeWindowComplete": (count,),
        "requiresReadingCheckpoint": (count,),
        "isCouplingOngoing": (count,),
        "finalize": (None,),
    }
    api = {}
    for method, (result, *args) in signatures.items():
        try:
            function = getattr(native, "precicec_" + method)
        except AttributeError as error:
            raise ValueError(f"Selected preCICE library lacks C binding precicec_{method}") from error
        function.restype, function.argtypes = result, args
        api[method] = function
    return api


def version(path):
    release = functions(path)["getVersionInformation"]().decode("ascii").split(";", 1)[0]
    if not release.startswith("3.5."):
        raise ValueError(f"Expected preCICE 3.5, got {release}")
    return release


def configuration(plan):
    def participant(name, output, incoming):
        other = "Solid" if name == "Fluid" else "Fluid"
        return f"""
  <participant name="{name}">
    <provide-mesh name="{name}-Nodes"/>
    <receive-mesh name="{other}-Nodes" from="{other}"/>
    <write-data name="{output}" mesh="{name}-Nodes"/>
    <read-data name="{incoming}" mesh="{name}-Nodes"/>
    <mapping:nearest-neighbor direction="read" from="{other}-Nodes" to="{name}-Nodes" constraint="consistent"/>
  </participant>"""

    flow, solid = (participant(*part) for part in PARTICIPANTS)
    return f"""<?xml version="1.0"?>
<precice-configuration>
  <data:vector name="Force"/>
  <data:vector name="Displacement"/>
  <mesh name="Fluid-Nodes" dimensions="3"><use-data name="Force"/><use-data name="Displacement"/></mesh>
  <mesh name="Solid-Nodes" dimensions="3"><use-data name="Force"/><use-data name="Displacement"/></mesh>
{flow}
{solid}
  <m2n:sockets acceptor="Fluid" connector="Solid" network="lo"/>
  <coupling-scheme:parallel-implicit>
    <participants first="Fluid" second="Solid"/>
    <max-time-windows value="{plan['steps']}"/>
    <time-window-size value="{plan['dt']}"/>
    <min-iterations value="2"/>
    <max-iterations value="{plan['maxIterations']}"/>
    <exchange data="Force" mesh="Fluid-Nodes" from="Fluid" to="Solid" initialize="true"/>
    <exchange data="Displacement" mesh="Solid-Nodes" from="Solid" to="Fluid" initialize="true"/>
    <absolute-or-relative-convergence-measure data="Force" mesh="Fluid-Nodes"
      abs-limit="{plan['forceToleranceN'] / 2}" rel-limit="{plan['relativeTolerance'] / 2}" strict="true"/>
    <absolute-or-relative-convergence-measure data="Displacement" mesh="Solid-Nodes"
      abs-limit="{plan['displacementToleranceM'] / 2}" rel-limit="{plan['relativeTolerance'] / 2}" strict="true"/>
    <acceleration:constant><relaxation value="{plan['relaxation']}"/></acceleration:constant>
  </coupling-scheme:parallel-implicit>
</precice-configuration>
"""


def participant(connection, directory, path, spec, coordinates, initial):
    label, outgoing, incoming = spec
    try:
        os.chdir(directory)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        with open(label + ".log", "x") as log:
            os.dup2(log.fileno(), 1)
            os.dup2(log.fileno(), 2)
        api = functions(path)
        mesh = (label + "-Nodes").encode()
        count = len(coordinates)
        ids = (c.c_int * count)()
        vector = c.c_double * (3 * count)

        def flattened(rows):
            return vector(*(component for xyz in rows for component in xyz))

        api["createParticipant"](label.encode(), b"precice.xml", 0, 1)
        api["setMeshVertices"](mesh, count, flattened(coordinates), ids)
        if api["requiresInitialData"]():
            api["writeData"](mesh, outgoing.encode(), count, ids, flattened(initial))
        api["initialize"]()
        connection.send(("ok", None))
        while True:
            operation, dt, values = connection.recv()
            if operation == "read":
                maximum = api["getMaxTimeStepSize"]()
                if not math.isclose(maximum, dt, rel_tol=1e-9, abs_tol=1e-14):
                    raise ValueError(f"{label} preCICE step {maximum:g} differs from requested {dt:g}")
                buffer = vector()
                writing = bool(api["requiresWritingCheckpoint"]())
                api["readData"](mesh, incoming.encode(), count, ids, min(dt, maximum), buffer)
                connection.send(("ok", (writing, [tuple(buffer[i:i + 3]) for i in range(0, len(buffer), 3)])))
            else:
                api["writeData"](mesh, outgoing.encode(), count, ids, flattened(values))
                api["advance"](min(dt, api["getMaxTimeStepSize"]()))
                complete = bool(api["isTimeWindowComplete"]())
                rollback = bool(api["requiresReadingCheckpoint"]())
                ongoing = bool(api["isCouplingOngoing"]())
                if not ongoing:
                    api["finalize"]()
                connection.send(("ok", (complete, rollback, ongoing)))
                if not ongoing:
                    break
    except (OSError, ValueError, EOFError, AttributeError) as error:
        try:
            connection.send(("error", str(error)))
        except (OSError, EOFError):
            pass
        sys.exit(1)
    finally:
        connection.close()


class Coupling:
    def __init__(self, directory, plan, path, coordinates, force, displacement):
        if not coordinates or len(coordinates) != len(set(coordinates)):
            raise ValueError("preCICE requires unique solid interface coordinates")
        if plan["maxIterations"] < 2:
            raise ValueError("preCICE requires at least two coupling iterations")
        self.directory, self.dt, self.path = directory, plan["dt"], path
        self.coordinates, self.initial = coordinates, (force, displacement)
        self.children = []
        self.finished = False
        directory.mkdir()
        (directory / "precice.xml").write_text(configuration(plan), encoding="utf-8")

    def __enter__(self):
        context = multiprocessing.get_context("fork")
        try:
            for spec, initial in zip(PARTICIPANTS, self.initial, strict=True):
                parent, child = context.Pipe()
                proc = context.Process(target=participant, daemon=True,
                    args=(child, self.directory, self.path, spec, self.coordinates, initial))
                try:
                    proc.start()
                except BaseException:
                    parent.close()
                    raise
                finally:
                    child.close()
                self.children.append((spec[0], proc, parent))
            self.receive()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_exc):
        for _, proc, conn in self.children:
            conn.close()
            if not self.finished and proc.is_alive():
                proc.terminate()
        for _, proc, _ in self.children:
            proc.join(timeout=2)
            if proc.is_alive():
                proc.kill()
                proc.join()
            proc.close()

    def receive(self):
        replies = []
        deadline = time.monotonic() + 15
        for label, _, connection in self.children:
            try:
                if not connection.poll(max(0., deadline - time.monotonic())):
                    raise RuntimeError(f"preCICE {label} did not respond before the handshake deadline")
                status, reply = connection.recv()
                if status != "ok":
                    raise RuntimeError(f"preCICE {label}: {reply}")
                replies.append(reply)
            except EOFError as error:
                log = self.directory / (label + ".log")
                tail = ""
                if log.is_file():
                    with log.open("rb") as stream:
                        stream.seek(max(0, log.stat().st_size - 1600))
                        tail = stream.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(f"preCICE {label} terminated: {tail}") from error
        return replies

    def exchange(self, operation, values):
        for (_, _, connection), data in zip(self.children, values, strict=True):
            connection.send((operation, self.dt, data))
        return self.receive()

    def read(self, first_iteration):
        (fluid_checkpoint, movement), (solid_checkpoint, force) = self.exchange("read", (None, None))
        if fluid_checkpoint != first_iteration or solid_checkpoint != first_iteration:
            raise RuntimeError("preCICE solver checkpoint flags disagree with the time window")
        if not all(math.isfinite(value) for field in (movement, force) for vector in field for value in vector):
            raise RuntimeError("preCICE returned a nonfinite interface field")
        return movement, force

    def advance(self, force, displacement, last_step):
        fluid, solid = self.exchange("advance", (force, displacement))
        complete, rollback, ongoing = fluid
        if fluid != solid or complete == rollback or ongoing != (not (last_step and complete)):
            raise RuntimeError("preCICE participants disagreed about rollback or time-window completion")
        self.finished = not ongoing
        return complete

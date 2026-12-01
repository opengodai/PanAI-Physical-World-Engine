"""Bounded subprocess transport for transactional coupling participants."""

from contextlib import ExitStack
from dataclasses import asdict
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import runpy
import select
import subprocess
import sys
import tempfile
import time


MAX_PACKET = 262144
REQUEST_TIMEOUT = 30.
WORKER_ENV = {"battery": "PANAI_BATTERY_PYTHON", "fmi-controller": "PANAI_FMI_PYTHON"}
OPERATIONS = frozenset({"observe", "advance", "allocate", "apply_event", "checkpoint", "restore_checkpoint"})


def encode(value):
    content = json.dumps(value, separators=(",", ":"), allow_nan=False).encode() + b"\n"
    if len(content) > MAX_PACKET:
        raise RuntimeError("Coupling protocol packet exceeds its limit")
    return content


class RemoteParticipant:
    def __init__(self, name, kind, config, directory, stack):
        self.name = name
        adapter = graph["ADAPTERS"][kind]
        self.inputs, self.outputs = adapter.inputs, adapter.outputs
        key = WORKER_ENV[kind]
        executable = Path(os.environ.get(key) or sys.executable)
        if not executable.is_absolute() or not os.access(executable, os.X_OK):
            raise ValueError(f"Set {key} to the absolute Python interpreter for {name}")
        self.elapsed, self.sequence = 0, 0
        self.buffer = bytearray()
        self.log = stack.enter_context(tempfile.TemporaryFile(dir=directory))
        self.reply, child = os.pipe()
        try:
            self.process = subprocess.Popen(
                [executable, "-I", "-B", Path(__file__).resolve(), str(child)], cwd=directory,
                stdin=subprocess.PIPE, stdout=self.log, stderr=self.log, pass_fds=(child,))
        except Exception:
            os.close(self.reply)
            raise
        finally:
            os.close(child)
        stack.callback(self.close)
        os.set_blocking(self.process.stdin.fileno(), False)
        self.identity = self.call("initialize", kind, name, config)
        self.identity["pid"] = self.process.pid

    def close(self):
        self.process.stdin.close()
        os.close(self.reply)
        try:
            self.process.wait(timeout=1.)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=1.)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def call(self, operation, *args):
        self.sequence += 1
        deadline = time.monotonic() + REQUEST_TIMEOUT
        data = memoryview(encode({"id": self.sequence, "op": operation, "args": args}))
        try:
            channel = self.process.stdin.fileno()
            while data:
                _, ready, _ = select.select([], [channel], [], max(0., deadline - time.monotonic()))
                if not ready:
                    raise TimeoutError("request pipe timed out")
                data = data[os.write(channel, data):]
            while b"\n" not in self.buffer:
                ready, _, _ = select.select([self.reply], [], [], max(0., deadline - time.monotonic()))
                if not ready:
                    raise TimeoutError("worker reply timed out")
                chunk = os.read(self.reply, 8192)
                if not chunk:
                    raise EOFError(f"worker closed its protocol pipe (status {self.process.poll()})")
                self.buffer.extend(chunk)
                if len(self.buffer) > MAX_PACKET:
                    raise ValueError("oversized worker reply")
            packet, _, remainder = self.buffer.partition(b"\n")
            self.buffer = remainder
            reply = json.loads(packet)
            if reply["id"] != self.sequence:
                raise ValueError("out-of-order worker reply")
            if "error" in reply:
                raise ValueError(reply["error"])
            self.elapsed = reply["elapsed"]
            return reply["value"]
        except (OSError, EOFError, ValueError, KeyError, TypeError) as error:
            raise RuntimeError(f"Participant {self.name} process failed during {operation}: {error}") from error

    def capture(self, stack):
        token = self.call("capture")
        stack.callback(self.release, token)
        return token

    def release(self, token):
        if self.process.poll() is None:
            try:
                self.call("release", token)
            except RuntimeError:
                # Failure to release a snapshot makes this worker unsuitable for another transaction.
                self.process.terminate()

    def restore(self, snapshot):
        self.call("restore", snapshot)

    def observe(self):
        return self.call("observe")

    def allocate(self, start, width, inputs, forcing):
        return self.call("allocate", start, width, inputs, forcing)

    def advance(self, start, width, inputs, forcing):
        diagnostics, balances = self.call("advance", start, width, inputs, forcing)
        return diagnostics, tuple(graph["Balance"](**balance) for balance in balances)

    def apply_event(self, event):
        self.call("apply_event", event)

    def checkpoint(self):
        return self.call("checkpoint")

    def restore_checkpoint(self, state, elapsed):
        self.call("restore_checkpoint", state, elapsed)


def initialize(kind, name, config, stack):
    pair = runpy.run_path(str(Path(__file__).with_name("physical_ai_fmi_tank.py")))
    spec = config["spec"]
    if kind == "battery":
        power = runpy.run_path(str(Path(__file__).with_name("physical_ai_coupled_power.py")), init_globals={"pair": pair})
        model = power["BatteryParticipant"](spec, config["cutoff"], config["width"], localize=config["localize"])
        canonical = json.dumps({"spec": spec, "cutoff": config["cutoff"]}, sort_keys=True,
                               separators=(",", ":"), allow_nan=False).encode()
        identity = {"sha256": hashlib.sha256(canonical).hexdigest(),
                    "distribution": "pybamm", "version": version("pybamm")}
    elif kind == "fmi-controller":
        from fmpy import extract, read_model_description
        from fmpy.fmi2 import FMU2Slave

        pair["validate_controller"](spec)
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=Path.cwd())))
        snapshot, digest, description, variables = pair["fmi_api"]["model_snapshot"](
            spec["modelId"], directory, read_model_description)
        caps = description.coSimulation
        if not (caps.canGetAndSetFMUstate and caps.canSerializeFMUstate):
            raise ValueError("FMU must support rollback and serialization")
        if config["localize"] and not caps.canHandleVariableCommunicationStepSize:
            raise ValueError("FMU cannot advance on variable communication steps")
        extracted = extract(str(snapshot), str(directory / "extracted"))
        fm = FMU2Slave(guid=description.guid, unzipDirectory=extracted,
                       modelIdentifier=caps.modelIdentifier, instanceName=name)
        model = pair["FmiController"](fm, spec, description, variables, config["initialLevel"], stack)
        stack.callback(fm.terminate)
        identity = {"sha256": digest, "distribution": "fmpy", "version": version("fmpy")}
    else:
        raise ValueError("Unknown process participant")
    identity["platform"] = [platform.system(), platform.machine()]
    return model, identity


def serve(fd):
    model, snapshots, sequence = None, {}, 0
    with os.fdopen(fd, "wb", buffering=0) as response, ExitStack() as lifetime:
        try:
            while packet := sys.stdin.buffer.readline(MAX_PACKET + 1):
                if len(packet) > MAX_PACKET or not packet.endswith(b"\n"):
                    raise ValueError("Invalid coupling protocol frame")
                request = json.loads(packet)
                sequence += 1
                if request["id"] != sequence:
                    raise ValueError("Unexpected coupling request sequence")
                operation, args = request["op"], request["args"]
                try:
                    if operation == "initialize" and model is None:
                        model, value = initialize(*args, lifetime)
                    elif model is None:
                        raise ValueError("Coupling participant is not initialized")
                    elif operation == "capture":
                        if len(snapshots) >= 16:
                            raise ValueError("Too many outstanding rollback states")
                        with ExitStack() as captured:
                            snapshot = model.capture(captured)
                            snapshots[sequence] = (snapshot, captured.pop_all())
                        value = sequence
                    elif operation == "restore":
                        value = model.restore(snapshots[args[0]][0])
                    elif operation == "release":
                        _, captured = snapshots.pop(args[0])
                        value = captured.close()
                    elif operation in OPERATIONS:
                        value = getattr(model, operation)(*args)
                        if operation == "advance":
                            diagnostics, balances = value
                            value = (diagnostics, [asdict(balance) for balance in balances])
                    else:
                        raise ValueError("Unsupported coupling operation")
                    reply = {"id": sequence, "value": value, "elapsed": model.elapsed}
                except Exception as error:
                    reply = {"id": sequence, "error": f"{type(error).__name__}: {str(error)[:600]}"}
                data = memoryview(encode(reply))
                while data:
                    data = data[response.write(data):]
        finally:
            for _, captured in reversed(list(snapshots.values())):
                captured.close()


if __name__ == "__main__":
    serve(int(sys.argv[1]))

"""Submit a reference job through the workbench and verify its artifacts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

BACKENDS = json.loads(Path(__file__).with_name("backends.json").read_bytes())


def verify(args, data):
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    if args.backend is None:
        for backend in BACKENDS:
            env["PANAI_" + backend.upper().replace("-", "_") + "_PYTHON"] = str(data / "absent-python")
    log = data / "workbench.log"
    with log.open("xb") as stream:
        server = subprocess.Popen([args.engine, "serve", "--port", "0", "--data", data], env=env,
                                  stdout=stream, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 55
        with log.open() as stream:
            while time.monotonic() < deadline:
                line = stream.readline().strip()
                if line.startswith("PanAI workbench: http://127.0.0.1:"):
                    break
                if server.poll() is not None:
                    raise RuntimeError(f"Workbench exited during startup ({server.returncode})")
                time.sleep(0.1)
            else:
                raise RuntimeError("Workbench start timed out")
        base = line.split()[-1] + "/api/v1"
        opener = build_opener(ProxyHandler({}))

        def request(path, body=None):
            encoded = None if body is None else json.dumps(body).encode()
            with opener.open(Request(base + path, encoded, headers={"Content-Type": "application/json"}),
                             timeout=5) as response:
                return response.read()

        def get(path, body=None):
            return json.loads(request(path, body))

        capabilities = {s["id"]: s for s in get("/capabilities")["solvers"] if s["command"] == "physical-ai"}
        assert set(capabilities) == set(BACKENDS)
        project = get("/projects", {"name": "Physical AI verification"})
        manual = {"projectId": project["id"], "nodes": [
            {"id": "manual", "command": "physical-ai", "args": ["capabilities"]}]}
        try:
            get("/jobs", manual)
        except HTTPError as error:
            assert error.code == 400 and "solver field" in json.load(error)["error"]
        else:
            raise AssertionError("Workbench accepted a probe as a native job")
        backend = args.backend or "newton"
        device = args.device or BACKENDS[backend]["devices"][0]
        task_args = ["--device", args.device] if args.device else []
        payload = args.scene or args.request
        if payload:
            option = capabilities[backend]["jsonOption"]
            assert option and (not args.scene or option == "--scene-json")
            task_args.extend([option, payload.read_bytes().decode("utf-8")])
        request_body = {"projectId": project["id"], "nodes": [
            {"id": "native", "solver": backend, "args": task_args}]}
        if args.reuse_with:
            request_body["nodes"].append({"id": "reuse", "solver": args.reuse_with,
                                          "inputFrom": "native", "dependsOn": ["native"]})
        if args.backend is None:
            assert not any(s["available"] for s in capabilities.values())
            try:
                get("/jobs", request_body)
            except HTTPError as error:
                assert error.code == 400 and "runtime is unavailable" in json.load(error)["error"]
                print("Backend entries advertised, unavailable job rejected")
                return
            raise AssertionError("Workbench accepted an unavailable backend")
        if not capabilities[backend]["available"]:
            raise RuntimeError(capabilities[backend].get("reason") or "Backend is unavailable")
        job = get("/jobs", request_body)
        url = "/jobs/" + job["id"]
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            job = get(url)
            if job["state"] in {"succeeded", "failed", "cancelled", "blocked"}:
                break
            time.sleep(1)
        else:
            get(url + "/cancel", {})
            raise RuntimeError("Native job timed out")
        node = job["nodes"][0]
        if node["exitCode"] != 0:
            raise RuntimeError(f"{backend} failed: {node['stdout'][-1600:]} {node['stderr'][-2000:]}")
        receipt_path = json.loads(node["stdout"].splitlines()[-1])["artifact"].removeprefix("artifacts/")
        artifacts = f"/projects/{project['id']}/artifacts/"
        receipt = get(artifacts + receipt_path)
        for filename, digest in receipt["sha256"].items():
            path = Path(receipt_path).parent / filename
            assert hashlib.sha256(request(artifacts + path.as_posix())).hexdigest() == digest
        assert receipt["backend"] == backend and receipt["device"] == device and receipt["sha256"]
        if payload:
            artifact_dir = (Path(receipt_path).parent).as_posix()
            name = BACKENDS[backend]["input"]["file"]
            assert request(artifacts + artifact_dir + "/" + name) == payload.read_bytes()
        if args.scene:
            world = json.loads(args.scene.read_bytes())
            steps = world["steps"]
            frames = [json.loads(line) for line in request(artifacts + artifact_dir + "/world-state.jsonl").splitlines()]
            assert [frame["step"] for frame in frames] == list(range(steps + 1))
            assert frames[-1]["bodies"] == receipt["metrics"]["finalBodies"]
            assert all(set(frame["bodies"]) == {body["id"] for body in world["bodies"]} for frame in frames)
        if args.reuse_with:
            consumer = job["nodes"][1]
            assert job["state"] == "succeeded", consumer["stderr"]
            followup = get(artifacts + consumer["resultArtifact"].removeprefix("artifacts/"))
            input_digest = receipt["sha256"][BACKENDS[backend]["input"]["file"]]
            assert consumer["inputArtifact"]["fromNode"] == "native"
            assert consumer["inputArtifact"]["sha256"] == input_digest
            assert followup["sha256"][BACKENDS[args.reuse_with]["input"]["file"]] == input_digest
            print(json.dumps({"reusedBy": args.reuse_with, "inputSha256": input_digest}))
        print(json.dumps(receipt))
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("--backend", choices=sorted(BACKENDS))
    parser.add_argument("--device", choices=["cpu", "cuda:0"])
    parser.add_argument("--timeout", type=int, default=360)
    parser.add_argument("--data", type=Path)
    payload = parser.add_mutually_exclusive_group()
    payload.add_argument("--scene", type=Path, help="Submit and verify a custom world")
    payload.add_argument("--request", type=Path, help="Submit a backend job JSON")
    parser.add_argument("--reuse-with", choices=sorted(BACKENDS), help="Reuse the input in a downstream node")
    options = parser.parse_args()
    if (options.scene or options.request) and not options.backend:
        parser.error("--scene and --request require --backend")
    if options.reuse_with and not (options.scene or options.request):
        parser.error("--reuse-with requires an explicit input")
    if options.data is None:
        with tempfile.TemporaryDirectory(dir=".") as directory:
            verify(options, Path(directory).resolve())
    else:
        options.data.mkdir()
        verify(options, options.data.resolve())

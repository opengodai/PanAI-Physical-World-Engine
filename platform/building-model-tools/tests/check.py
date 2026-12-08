"""Verify the standalone civil model producers without engine imports."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


CASES = {
    "building_wall": ("building-wall-example.json",
                      "7f2ad9f961956dd34355528e026ef783740314dee5175c97b63b4041f5eaca8c"),
    "building_thermal_bridge": ("building-thermal-bridge-example.json",
                                "8f659c394840eb7ff4b843ebeb2ddb25e625da309ae6182ca5a8cc419505ce4c"),
    "building_energy_model": ("building-energy-example.json",
                              "bea5801c6a24ba84e90367a32d8b9ba4d16ada77e2633b68ae46faac2908a7f7"),
}


def main():
    tools = Path(sys.argv[1]).resolve()
    fixtures = Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        for name, (fixture, expected) in CASES.items():
            output = scratch / (name + ".json")
            subprocess.run([sys.executable, "-I", "-S", "-B", str(tools / (name + ".py")),
                            str(fixtures / fixture), str(output)], cwd=scratch,
                           check=True, timeout=15)
            actual = hashlib.sha256(output.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            if actual != expected:
                raise AssertionError(f"{name}: output changed: {actual}")
            print(f"{name}: matches legacy fixture SHA256")
        invalid = json.loads((fixtures / "building-energy-example.json").read_text())
        invalid["walls"][0]["outsideRoom"] = "unknown"
        request = scratch / "invalid.json"
        request.write_text(json.dumps(invalid))
        result = scratch / "invalid-result.json"
        rejected = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(tools / "building_energy_model.py"),
             str(request), str(result)], cwd=scratch, capture_output=True, timeout=15)
        if rejected.returncode == 0 or result.exists() or b"Invalid neighboring room" not in rejected.stderr:
            raise AssertionError("Invalid room relation was not rejected")
        print("Unknown neighboring room: rejected without output")


if __name__ == "__main__":
    main()

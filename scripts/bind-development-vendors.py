#!/usr/bin/env python3
"""Generate target-local bindings for SDKs already obtained under vendor authorization."""
import argparse
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NATIVE = json.loads((REPO/"development/native-lock.json").read_text())
REMOTE = json.loads((REPO/"development/remote-recovery-lock.json").read_text())

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("vendor_root", type=Path, help="Authorized SDK directory tree or an existing local bindings JSON")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    supplied = json.loads(args.vendor_root.read_text()) if args.vendor_root.is_file() else {}
    components = dict(supplied.get("components", {}))
    for name in REMOTE["externalVendorComponents"]:
        root = (Path(components[name]) if name in components else args.vendor_root/name).resolve()
        spec = NATIVE["components"][name]
        checks = dict(spec.get("observedAnchorSha256", {}))
        checks.update(REMOTE.get("vendorRequiredAnchors", {}).get(name, {}))
        for relative in spec.get("requiredFiles", []):
            if not (root/relative).is_file():
                raise ValueError(f"Missing authorized SDK file: {name}/{relative}")
        for relative, expected in checks.items():
            file = root/relative
            if not file.is_file():
                raise ValueError(f"Missing authorized SDK anchor: {name}/{relative}")
            with file.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"SDK anchor mismatch: {name}/{relative}")
        components[name] = str(root)
        print("Verified vendor binding", name)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    supplied["components"] = components
    args.output.write_text(json.dumps(supplied, indent=2)+"\n")

if __name__ == "__main__":
    main()

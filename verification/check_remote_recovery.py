#!/usr/bin/env python3
"""Check remote recovery lock coverage and fail-closed artifact handling."""
import hashlib
import runpy
import tempfile
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[1]
M = runpy.run_path(str(REPO/"scripts/prepare-remote-development.py"))
profiles = M["LOCK"]["locallyAcquiredRuntimes"]
required = set(M["RUNTIMES"]["requiredProfiles"])
assert set(profiles) | {"system-gdal"} == required
for name, spec in profiles.items():
    assert set(spec["files"]) == set(spec["origins"]), name
    for filename, expected in spec["files"].items():
        M["filename"](filename)
        origin = spec["origins"][filename]
        assert origin["sha256"] == expected
        assert urlparse(origin["source"]).hostname in M["HOSTS"]
assert len(M["RUNTIMES"]["profiles"]["system-gdal"]["hostDependencyArtifacts"]) == 131

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    src = root/"source"
    src.write_bytes(b"verified")
    expected = hashlib.sha256(b"verified").hexdigest()
    target = root/"target"
    M["copy_exact"](src, target, expected)
    assert target.read_bytes() == b"verified"
    for wrong in ("0"*64,):
        try:
            M["copy_exact"](src, root/"wrong", wrong)
        except ValueError:
            pass
        else:
            raise AssertionError("Checksum mismatch accepted")
    link = root/"link"
    link.symlink_to(src)
    try:
        M["copy_exact"](link, root/"bad", expected)
    except ValueError:
        pass
    else:
        raise AssertionError("Symlink source accepted")

print("Remote recovery lock coverage: 28/28; checksum and symlink rejection passed")

"""Compare the existing interpreter environment to the observed baseline pins."""
from importlib import metadata
from pathlib import Path
import sys


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}")
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, expected = line.split("==", 1)
        observed = metadata.version(name)
        if observed != expected:
            raise AssertionError(f"{name}: expected {expected}, got {observed}")
        print(f"{name}=={observed}")

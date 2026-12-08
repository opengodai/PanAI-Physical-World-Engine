import os
from pathlib import Path

ENGINE_ROOT = Path(__file__).resolve().parents[1]
PLATFORM_ROOT = Path(os.environ.get(
    "PANAI_PLATFORM_SOURCE_DIR",
    str(ENGINE_ROOT.parent / "PanAI-Physical-World-Platform"),
))


def physical_ai(name):
    return PLATFORM_ROOT / "platform" / "physical-ai" / name

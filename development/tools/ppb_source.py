"""Shared reviewed source pins for the two PPB 3 table generators."""
import hashlib
from pathlib import Path

REVISION = "7cd6f23075cc5ade981e73fce4fee007d1a3bc1e"
TARGET = Path(__file__).resolve().parents[1] / "src/main/application/morphbench/physics/havok"
PIN = {
    "LICENSE": "fd7ede4596660f693e133d25c7ace342b87647ca0d11b29ff4a36f7b00d3cf39",
    "src/CapsuleDescriptor.inc": "ed67611284232e6fe2946c3fc36c0ecfbf2bca9f916a600c6b3ff58daf72802d",
    "src/PelvisFollowData.inc": "11bce37b0ffc8882a343efe2521f360c0ea18fda1d294789e27ab2e9ca28ea2a",
    "src/BodyFollowData.inc": "f25cf15bb1fb1a5ae2f58ea19b6d07b63e0ec993566e5eff0304dcff5a5d5597",
}


def source(root, name):
    text = (root / name).read_text(encoding="utf-8-sig")
    if hashlib.sha256(text.encode()).hexdigest() != PIN[name]:
        raise ValueError(f"Unreviewed source {name}")
    return text

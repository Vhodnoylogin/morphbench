"""Author independent positive and negative hand contacts without installing them."""
from pathlib import Path

SOURCE = Path(__file__).parent / "fixtures/hand-physics"
LF12, LF22 = "NPC L Finger12 [LF12]", "NPC L Finger22 [LF22]"


def cbpc(enabled):
    # Keep the fitted HIMBO centres. Use just one collider for event attribution.
    original = (SOURCE / "CBPCollisionConfig-HIMBO.txt").read_text().splitlines()
    lines = ["[AffectedNodes]", LF12, "[ColliderNodes]", LF22]
    for name in (LF12, LF22):
        key = f"[{name}]"
        row = original[original.index(key) + 1]
        if name == LF22:
            spheres = []
            for field in row.split(" | "):
                x, y, z, _ = field.split(",")
                spheres.append(",".join([x if enabled else "180", y, z, "3.0"]))
            row = " | ".join(spheres)
        lines.extend([key, row])
    return "\r\n".join(lines) + "\r\n"


def fsmp(enabled):
    # Explicitly diagnostic. Stock bone-only XML cannot report skin contacts.
    source = (SOURCE / "MBHand.xml").read_text()
    shapes = []
    for index in (1, 2):
        other = str(3 - index) if enabled else "absent"
        shapes.append(f'''  <per-vertex-shape name="HIMBO - Hands">
    <margin>1.0</margin>
    <shared>private</shared>
    <tag>MB.test.{index}</tag>
    <can-collide-with-tag>MB.test.{other}</can-collide-with-tag>
    <can-collide-with-bone>NPC R Finger{index}2 [RF{index}2]</can-collide-with-bone>
  </per-vertex-shape>
''')
    return source.replace("</system>", "".join(shapes) + "</system>")

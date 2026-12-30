"""Run with the path of the compiled trip_dump test adapter."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def verify(reader, root):
    path = root / "Проверка.tri"

    def check(data, expected=None):
        path.write_bytes(data)
        result = subprocess.run([reader, path], capture_output=True, timeout=5)
        if (result.returncode, result.stdout) != ((1, b"") if expected is None else (0, expected)):
            raise AssertionError((data, result))

    header = b"PIRT\x01\x00\x01\xa4\x01\x00"
    field = b"\x01F" + struct.pack("<fH", 2**-20, 2) + bytes(8) + struct.pack("<Hhhh", 65535, -1, 0, 1)
    data = header + field
    expected = (struct.pack("<I", 3) + "€".encode() + struct.pack("<IcIHfff", 1, b"F", 1, 65535, -2**-20, 0, 2**-20))
    check(data, expected)
    check(b"\0" + data[1:] + b"opaque UV", expected)
    for n in range(len(data)):
        check(data[:n])
    check(b"XXXX" + data[4:])
    check(data.replace(b"F", b"\0"))
    check(header[:-2] + b"\x02\0" + field * 2)
    check(b"PIRT\x02\0" + data[6:] * 2)
    for scale in (float("nan"), float("inf"), -float("inf")):
        check(header + field[:2] + struct.pack("<f", scale) + field[6:])
    print("TRIP boundaries passed")


if __name__ == "__main__":
    reader = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=reader.parent) as directory:
        verify(reader, Path(directory))

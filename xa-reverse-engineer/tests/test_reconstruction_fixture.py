"""End-to-end comparison of two owned parser fixtures using only the standard library."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REFERENCE = """import sys
settings = dict(item.split("=", 1) for item in sys.argv[1:] if "=" in item)
if "mode" in settings:
    print(settings["mode"])
else:
    print("missing mode", file=sys.stderr)
    sys.exit(2)
"""
RECONSTRUCTION = """import sys
for item in reversed(sys.argv[1:]):
    if item.startswith("mode="):
        print(item[5:])
        break
else:
    print("missing mode", file=sys.stderr)
    sys.exit(2)
"""


def observe(program, arguments):
    result = subprocess.run([sys.executable, "-I", str(program), *arguments],
                            capture_output=True, text=True, timeout=10)
    return result.returncode, result.stdout, result.stderr


class ReconstructionFixture(unittest.TestCase):
    def test_clean_build_and_behavior_comparison(self):
        cases = [("mode=quiet",), ("mode=first", "mode=last"), ("color=blue",)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "reference.py"
            original.write_text(REFERENCE, encoding="utf-8")
            expected = [observe(original, args) for args in cases]
            self.assertEqual(expected, [(0, "quiet\n", ""), (0, "last\n", ""), (2, "", "missing mode\n")])
            for name, code, mismatches in [
                ("matching", RECONSTRUCTION, []),
                ("incorrect", RECONSTRUCTION.replace("sys.exit(2)", "sys.exit(1)"), [2]),
            ]:
                with self.subTest(build=name):
                    source = root / name
                    source.mkdir()
                    (source / "__main__.py").write_text(code, encoding="utf-8")
                    artifact = root / (name + ".pyz")
                    subprocess.run([sys.executable, "-I", "-m", "zipapp", str(source),
                                    "-o", str(artifact)], check=True, timeout=10)
                    actual = [observe(artifact, args) for args in cases]
                    self.assertEqual([i for i in range(len(cases)) if actual[i] != expected[i]], mismatches)

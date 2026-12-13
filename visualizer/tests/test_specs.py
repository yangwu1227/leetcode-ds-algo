"""
Generic tests that run against every `viz/*_spec.py` in the repository.

For each problem the suite verifies every preset trace, fuzzes every variant with random
inputs, checks that custom input parsing rejects bad text, runs the C++ solution against the
reference oracle, and confirms the generated files are current.
"""

import os
import random
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional

from visualizer import build
from visualizer.tracer.bundle import REPO_ROOT, ProblemContext, trace_variant

SPECS = build.discover_specs(REPO_ROOT)
FUZZ_CASES = 150
CPP_RANDOM_CASES = 400


def find_compiler() -> Optional[List[str]]:
    """
    Finds a working C++17 compiler, honoring the `CXX` environment variable first.

    Returns
    -------
    Optional[List[str]]
        The compiler command split into arguments, or None if nothing compiles a probe file.
    """
    candidates = [os.environ.get("CXX", ""), "c++", "g++", "clang++"]
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "probe.cpp"
        probe.write_text("#include <vector>\nint main() { return std::vector<int>{}.size(); }\n")
        for candidate in filter(None, candidates):
            command = shlex.split(candidate)
            try:
                result = subprocess.run(
                    [*command, "-std=c++17", str(probe), "-o", str(Path(tmp) / "probe")],
                    capture_output=True,
                    timeout=60,
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            if result.returncode == 0:
                return command
    return None


class SpecTests(unittest.TestCase):
    """
    Verifies every problem spec end to end.
    """

    def test_specs_exist(self) -> None:
        self.assertTrue(SPECS, "No viz/*_spec.py files were found")

    def test_preset_traces_pass_all_checks(self) -> None:
        for spec_path in SPECS:
            context = ProblemContext(spec_path)
            for variant in context.spec.variants:
                for case in context.spec.cases:
                    with self.subTest(spec=spec_path.name, variant=variant.key, case=case.key):
                        trace = trace_variant(context, variant, case.args)
                        self.assertIsNone(trace["error"])
                        self.assertFalse(trace["truncated"])
                        self.assertEqual(trace["checks"], dict.fromkeys(trace["checks"], True))

    def test_random_inputs_pass_all_checks(self) -> None:
        for spec_path in SPECS:
            context = ProblemContext(spec_path)
            if context.spec.random_args is None:
                continue
            rng = random.Random(f"{context.spec.key}-fuzz")
            for _ in range(FUZZ_CASES):
                args = context.spec.random_args(rng)
                for variant in context.spec.variants:
                    with self.subTest(spec=spec_path.name, variant=variant.key, args=args):
                        trace = trace_variant(context, variant, args)
                        self.assertEqual(trace["checks"], dict.fromkeys(trace["checks"], True))

    def test_custom_input_parsing(self) -> None:
        for spec_path in SPECS:
            spec = ProblemContext(spec_path).spec
            with self.subTest(spec=spec_path.name):
                self.assertIsInstance(spec.parse_input(spec.input_example), dict)
                for bad in ("", "[1, 'a']", "not a list", "[" + ", ".join(["1"] * 500) + "]"):
                    try:
                        spec.parse_input(bad)
                    except ValueError:
                        continue
                    # An empty input is legitimate for some problems; anything else must be rejected
                    self.assertEqual(bad, "", f"The input {bad[:40]!r} should be rejected")

    def test_cpp_solutions_match_reference(self) -> None:
        compiler = find_compiler()
        if compiler is None:
            self.skipTest("No working C++17 compiler; set CXX to enable this test")
        for spec_path in SPECS:
            context = ProblemContext(spec_path)
            spec = context.spec
            if spec.cpp_check is None or spec.cpp is None:
                continue
            rng = random.Random(f"{spec.key}-cpp")
            inputs = [dict(case.args) for case in spec.cases]
            if spec.random_args is not None:
                inputs += [spec.random_args(rng) for _ in range(CPP_RANDOM_CASES)]
            with tempfile.TemporaryDirectory() as tmp, self.subTest(spec=spec_path.name):
                binary = Path(tmp) / "harness"
                sources = [spec_path.parent / spec.cpp_check.harness, context.cpp_path]
                compiled = subprocess.run(
                    [
                        *compiler,
                        "-std=c++17",
                        "-Wall",
                        "-Wextra",
                        "-o",
                        str(binary),
                        *map(str, sources),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(compiled.returncode, 0, compiled.stderr)
                stdin = "\n".join(spec.cpp_check.encode(args) for args in inputs) + "\n"
                run = subprocess.run(
                    [str(binary)], input=stdin, capture_output=True, text=True, timeout=60
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                outputs = run.stdout.split("\n")[: len(inputs)]
                for args, line in zip(inputs, outputs):
                    self.assertEqual(
                        spec.cpp_check.decode(line), spec.reference(args), f"Input {args}"
                    )

    @unittest.skipUnless(
        sys.version_info[:2] == build.PYODIDE_PYTHON, "Generated files are built with Python 3.12"
    )
    def test_generated_files_are_current(self) -> None:
        self.assertEqual(build.main(["--check"]), 0, "Run python3.12 -m visualizer.build")


if __name__ == "__main__":
    unittest.main()

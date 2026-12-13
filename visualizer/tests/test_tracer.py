"""
Unit tests for the generic tracer: recording, step construction, condition evaluation, cell
access detection, structural edits, and anchors.

Run from the repository root with `python3.12 -m unittest discover -s visualizer/tests -t .`.
"""

import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List

from visualizer.tracer.bundle import load_module
from visualizer.tracer.recorder import EventLimitExceeded, Recording, record
from visualizer.tracer.source import analyze_function
from visualizer.tracer.steps import Step, build_steps

SAMPLE = textwrap.dedent(
    """
    def scan(s, i):
        if i < len(s) and s[i] != " ":
            return True
        return False


    def pick(nums, i):
        value = 0 if i == 0 else nums[i - 1]
        return value


    def loop(nums):
        total = 0
        for x in nums:
            total += x
        k = 0
        while k < 2:
            k += 1
        return total


    def edits(result):
        result.insert(0, 4)
        result.append(9)
        last = result.pop()
        result[-1] = 7
        return result


    def spin():
        k = 0
        while True:
            k += 1


    def twice(x):
        x += 1
        x += 1
        return x
    """
)


class TracerTests(unittest.TestCase):
    """
    Exercises the tracer against small functions with known behavior.
    """

    tmp: tempfile.TemporaryDirectory
    path: Path
    module: ModuleType
    recording: Recording

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.tmp.name) / "sample.py"
        cls.path.write_text(SAMPLE, encoding="utf-8")
        cls.module = load_module(cls.path, "algoviz_test_sample")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def trace(self, name: str, *args: Any, max_events: int = 1000) -> List[Step]:
        func = getattr(self.module, name)
        recording = record(lambda: func(*args), func.__code__, max_events=max_events)
        source = analyze_function(str(self.path), name)
        self.recording = recording
        return build_steps(recording, source, self.module.__dict__)

    def condition(self, step: Step) -> Dict[str, Any]:
        assert step.condition is not None
        return step.condition

    def step_at(self, steps: List[Step], text: str) -> Step:
        lines = self.path.read_text().splitlines()
        return next(step for step in steps[1:] if text in lines[step.line - 1])

    def test_short_circuit_skips_unevaluated_operand(self) -> None:
        # The right operand would raise IndexError if evaluated, so it must be skipped
        steps = self.trace("scan", "ab", 2)
        step = self.step_at(steps, "if i < len(s)")
        self.assertEqual(self.condition(step)["subst"], "2 < 2 and (not evaluated)")
        self.assertIs(self.condition(step)["value"], False)
        self.assertEqual(step.accesses.reads, {})
        self.assertEqual(step.flow, "skip")
        self.assertTrue(step.flow_consistent)

    def test_condition_substitutes_values_and_records_reads(self) -> None:
        steps = self.trace("scan", "a b", 1)
        step = self.step_at(steps, "if i < len(s)")
        self.assertEqual(self.condition(step)["subst"], "1 < 3 and ' ' != ' '")
        self.assertEqual(step.accesses.reads, {"s": [1]})

    def test_conditional_expression_reads_only_taken_branch(self) -> None:
        # With i == 0 the else branch would read nums[-1]; that read never happens
        steps = self.trace("pick", [5, 6], 0)
        self.assertEqual(self.step_at(steps, "value = 0 if").accesses.reads, {})
        steps = self.trace("pick", [5, 6], 2)
        self.assertEqual(self.step_at(steps, "value = 0 if").accesses.reads, {"nums": [1]})

    def test_steps_chain_before_and_after(self) -> None:
        steps = self.trace("loop", [1, 2])
        self.assertEqual(steps[0].after, {"nums": [1, 2]})
        for previous, current in zip(steps, steps[1:]):
            self.assertEqual(current.before, previous.after)
            self.assertEqual(previous.next_line, current.line)
        self.assertTrue(steps[-1].returned)
        self.assertEqual(steps[-1].return_value, 3)
        self.assertIsNone(steps[-1].next_line)

    def test_loop_flow_labels(self) -> None:
        steps = self.trace("loop", [1, 2])
        lines = self.path.read_text().splitlines()
        flows = [step.flow for step in steps[1:] if "for x in nums" in lines[step.line - 1]]
        self.assertEqual(flows, ["iterate", "iterate", "exhausted"])
        flows = [step.flow for step in steps[1:] if "while k < 2" in lines[step.line - 1]]
        self.assertEqual(flows, ["enter", "enter", "exit"])
        self.assertTrue(all(step.flow_consistent for step in steps))

    def test_structural_edits_are_detected_from_calls(self) -> None:
        steps = self.trace("edits", [4])
        insert = self.step_at(steps, "result.insert(0, 4)")
        # The values alone are ambiguous ([4] -> [4, 4]); the call's argument says index 0
        self.assertEqual(insert.edits, {"result": {"op": "insert", "at": 0, "shifted": 1}})
        self.assertEqual(insert.cells, {"result": [0]})
        append = self.step_at(steps, "result.append(9)")
        self.assertEqual(append.edits, {"result": {"op": "insert", "at": 2, "shifted": 0}})
        pop = self.step_at(steps, "last = result.pop()")
        self.assertEqual(pop.edits, {"result": {"op": "remove", "at": 2, "shifted": 0}})

    def test_negative_index_write_is_normalized(self) -> None:
        steps = self.trace("edits", [4])
        step = self.step_at(steps, "result[-1] = 7")
        self.assertEqual(step.accesses.writes, {"result": [1]})
        self.assertEqual(step.cells, {"result": [1]})

    def test_event_limit_truncates_infinite_loop(self) -> None:
        steps = self.trace("spin", max_events=50)
        self.assertTrue(self.recording.truncated)
        self.assertIsInstance(self.recording.error, EventLimitExceeded)
        self.assertLessEqual(len(steps), 50)

    def test_changed_variables_and_reassignment(self) -> None:
        steps = self.trace("twice", 1)
        changed = [step.changed for step in steps[1:3]]
        self.assertEqual(changed, [["x"], ["x"]])

    def test_tracing_restores_previous_trace_function(self) -> None:
        previous = sys.gettrace()
        self.trace("loop", [1])
        self.assertIs(sys.gettrace(), previous)

    def test_anchor_resolution(self) -> None:
        source = analyze_function(str(self.path), "twice")
        first = source.resolve_anchor(("x += 1", 1))
        second = source.resolve_anchor(("x += 1", 2))
        self.assertEqual(second, first + 1)
        self.assertEqual(source.resolve_anchor("return x"), second + 1)
        with self.assertRaises(ValueError):
            source.resolve_anchor("x += 1")
        with self.assertRaises(ValueError):
            source.resolve_anchor(("x += 1", 3))


if __name__ == "__main__":
    unittest.main()

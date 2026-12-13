"""
Builds the JSON data bundle the web player consumes, offline or inside Pyodide.

The same functions produce the preset traces at build time and the custom-input traces in the
browser, so both paths share one implementation and cannot drift apart.
"""

import copy
import importlib.util
import json
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import CodeType, ModuleType
from typing import Any, Dict, List, Optional, Tuple

from .evaluate import to_jsonable
from .recorder import record
from .source import Anchor, FunctionSource, analyze_function, resolve_anchor
from .spec import ArrayView, Case, ProblemSpec, StepContext, Variant
from .steps import Step, build_steps

SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parents[2]
TRACER_DIR = Path(__file__).resolve().parent


def load_module(path: Path, name: str) -> ModuleType:
    """
    Imports a Python file as a fresh module without touching `sys.path`.

    Parameters
    ----------
    path : Path
        The file to import.
    name : str
        A unique module name.

    Returns
    -------
    ModuleType
        The executed module.
    """
    module_spec = importlib.util.spec_from_file_location(name, path)
    if module_spec is None or module_spec.loader is None:
        raise ImportError(f"The file {path} cannot be imported")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def load_spec(spec_path: Path) -> ProblemSpec:
    """
    Imports a spec file and returns its `SPEC` object.

    Parameters
    ----------
    spec_path : Path
        The path of a `*_spec.py` file.

    Returns
    -------
    ProblemSpec
        The declared problem spec.
    """
    module = load_module(spec_path, f"algoviz_spec_{spec_path.stem}")
    spec = getattr(module, "SPEC", None)
    if not isinstance(spec, ProblemSpec):
        raise TypeError(f"The spec file {spec_path} must define SPEC as a ProblemSpec")
    return spec


def resolve_callable(module: ModuleType, qualname: str) -> CodeType:
    """
    Finds the code object of a function inside a module by dotted name.

    Parameters
    ----------
    module : ModuleType
        The solution module.
    qualname : str
        A dotted name such as `Solution.sorted_squares_for`.

    Returns
    -------
    CodeType
        The function's code object, which identifies its frames during tracing.
    """
    obj: Any = module
    for part in qualname.split("."):
        obj = getattr(obj, part)
    func = getattr(obj, "__func__", obj)
    return func.__code__


def cpp_range(lines: List[str], signature_line: int) -> Tuple[int, int]:
    """
    Finds the line range of a C++ function from its signature to its closing brace.

    Parameters
    ----------
    lines : List[str]
        The C++ file lines; index 0 holds line 1.
    signature_line : int
        The line where the signature starts.

    Returns
    -------
    Tuple[int, int]
        The inclusive line range.
    """
    depth = 0
    opened = False
    for number in range(signature_line, len(lines) + 1):
        for char in lines[number - 1]:
            if char == "{":
                depth += 1
                opened = True
            elif char == "}":
                depth -= 1
        if opened and depth == 0:
            return signature_line, number
    raise ValueError(f"The C++ function starting at line {signature_line} never closes")


class ProblemContext:
    """
    A loaded spec together with its solution module and analyzed sources.

    Parameters
    ----------
    spec_path : Path
        The path of the spec file.
    """

    def __init__(self, spec_path: Path):
        self.spec_path = spec_path.resolve()
        self.spec = load_spec(self.spec_path)
        self.solution_path = (self.spec_path.parent / self.spec.solution).resolve()
        self.module = load_module(self.solution_path, f"algoviz_solution_{self.spec.key}")
        self.sources: Dict[str, FunctionSource] = {
            variant.key: analyze_function(str(self.solution_path), variant.qualname)
            for variant in self.spec.variants
        }
        self.cpp_lines: Optional[List[str]] = None
        self.cpp_span: Optional[Tuple[int, int]] = None
        if self.spec.cpp is not None:
            cpp_path = (self.spec_path.parent / self.spec.cpp.path).resolve()
            self.cpp_path = cpp_path
            self.cpp_lines = cpp_path.read_text(encoding="utf-8").splitlines()
            signature = resolve_anchor(
                tuple(self.cpp_lines),
                1,
                len(self.cpp_lines),
                self.spec.cpp.signature,
                str(cpp_path),
            )
            self.cpp_span = cpp_range(self.cpp_lines, signature)

    def variant(self, key: str) -> Variant:
        """
        Looks up a variant by key.

        Parameters
        ----------
        key : str
            The variant key.

        Returns
        -------
        Variant
            The matching variant.
        """
        return next(variant for variant in self.spec.variants if variant.key == key)

    def anchor_lines(self, variant: Variant, anchors: Iterable[Anchor]) -> Dict[Anchor, int]:
        """
        Resolves Python anchors of a variant to line numbers.

        Parameters
        ----------
        variant : Variant
            The variant whose function range is searched.
        anchors : Iterable[Anchor]
            The anchors to resolve.

        Returns
        -------
        Dict[Anchor, int]
            Each anchor mapped to its line.
        """
        source = self.sources[variant.key]
        return {anchor: source.resolve_anchor(anchor) for anchor in anchors}

    def cpp_map(self, variant: Variant) -> Dict[int, int]:
        """
        Resolves a variant's Python-to-C++ anchor pairs to a line mapping.

        Parameters
        ----------
        variant : Variant
            The variant to map.

        Returns
        -------
        Dict[int, int]
            Python line numbers mapped to C++ line numbers.
        """
        if not variant.cpp_lines or self.cpp_lines is None or self.cpp_span is None:
            return {}
        python_lines = self.anchor_lines(variant, variant.cpp_lines)
        first, last = self.cpp_span
        return {
            python_lines[py_anchor]: resolve_anchor(
                tuple(self.cpp_lines), first, last, cpp_anchor, str(self.cpp_path)
            )
            for py_anchor, cpp_anchor in variant.cpp_lines.items()
        }


def sparse(record: Dict[str, Any], keep: Any) -> Dict[str, Any]:
    """
    Drops empty fields from a step record to keep bundles small.

    Parameters
    ----------
    record : Dict[str, Any]
        The full step record.
    keep : Collection[str]
        Keys that are kept even when empty, such as a legitimate `None` return value.

    Returns
    -------
    Dict[str, Any]
        The record without keys whose value is None, False, or an empty container. A `flowOk`
        of True is the default and is dropped too, so only inconsistencies are stored.
    """
    return {
        key: value
        for key, value in record.items()
        if key in keep
        or (
            value is not None
            and value is not False
            and value != []
            and value != {}
            and not (key == "flowOk" and value is True)
        )
    }


def encode_vars(state: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    Encodes a variable snapshot as JSON values plus the types JSON cannot express.

    Parameters
    ----------
    state : Mapping[str, Any]
        A snapshot of local variables.

    Returns
    -------
    Tuple[Dict[str, Any], Dict[str, str]]
        The values by name, and type names for variables whose type is not implied by their
        JSON form, such as tuples, deques, and sets.
    """
    values = {name: to_jsonable(value) for name, value in state.items()}
    types = {
        name: type(value).__name__
        for name, value in state.items()
        if not isinstance(value, (type(None), bool, int, float, str, list, dict))
    }
    return values, types


def encode_array(view: ArrayView, step: Step) -> Dict[str, Any]:
    """
    Encodes the per-step part of one sequence view.

    Parameters
    ----------
    view : ArrayView
        How the sequence should be drawn.
    step : Step
        The step being encoded.

    Returns
    -------
    Dict[str, Any]
        Pointer positions under `p`, previous positions of pointers that moved under `pv`, and
        regions under `r`. Values are not repeated; the player reads them from the variables.
    """
    positions: Dict[str, int] = {}
    previous: Dict[str, int] = {}
    for var in view.pointers:
        index = step.after.get(var)
        if not isinstance(index, int) or isinstance(index, bool):
            continue
        positions[var] = index
        before = step.before.get(var)
        if isinstance(before, int) and not isinstance(before, bool) and before != index:
            previous[var] = before
    regions: Dict[str, List[int]] = {}
    if view.regions is not None and step.after.get(view.name) is not None:
        regions = {name: sorted(set(indices)) for name, indices in view.regions(step.after).items()}
    return sparse({"p": positions, "pv": previous, "r": regions}, keep=set())


def trace_variant(
    context: ProblemContext, variant: Variant, args: Mapping[str, Any]
) -> Dict[str, Any]:
    """
    Traces one variant on one input and encodes the result for the player.

    The output is verified three ways: the traced result must equal an untraced call (tracing
    must not change behavior), it must equal the spec's reference oracle, and every evaluated
    branch condition must agree with the branch Python actually took.

    Parameters
    ----------
    context : ProblemContext
        The loaded problem.
    variant : Variant
        The implementation to trace.
    args : Mapping[str, Any]
        The call arguments.

    Returns
    -------
    Dict[str, Any]
        The encoded trace with its steps and verification results.
    """
    spec = context.spec
    source = context.sources[variant.key]
    target = resolve_callable(context.module, variant.qualname)
    recording = record(
        lambda: variant.call(context.module, copy.deepcopy(args)),
        target,
        max_events=spec.max_events,
    )
    steps = build_steps(recording, source, context.module.__dict__)

    expected = spec.reference(copy.deepcopy(args))
    untraced: Any = None
    if not recording.truncated and recording.error is None:
        untraced = variant.call(context.module, copy.deepcopy(args))

    note_lines = context.anchor_lines(variant, variant.notes)
    if len(set(note_lines.values())) != len(note_lines):
        raise ValueError(f"Two note anchors of variant {variant.key!r} resolve to the same line")
    notes = {line: variant.notes[anchor] for anchor, line in note_lines.items()}
    checkpoints = set(context.anchor_lines(variant, variant.checkpoints).values())
    cpp_map = context.cpp_map(variant)

    encoded: List[Dict[str, Any]] = []
    for step in steps:
        note_fn = notes.get(step.line) if step.index > 0 else None
        condition_value = None if step.condition is None else step.condition["value"]
        note = None
        if note_fn is not None:
            note = note_fn(StepContext(step.before, step.after, condition_value, step.flow, args))
        invariants = None
        # Invariants are checked on the state at the checkpoint, before the checkpoint line runs
        if step.index > 0 and step.line in checkpoints:
            invariants = [
                {"text": invariant.text, "ok": invariant.check(step.before)}
                for invariant in variant.invariants
            ]
        values, types = encode_vars(step.after)
        encoded.append(
            sparse(
                {
                    "line": step.line,
                    "next": step.next_line,
                    "vars": values,
                    "types": types,
                    "changed": step.changed,
                    "cells": step.cells,
                    "edits": step.edits,
                    "reads": step.accesses.reads,
                    "writes": step.accesses.writes,
                    "cond": step.condition,
                    "flow": step.flow,
                    "flowOk": step.flow_consistent,
                    "note": note,
                    "arrays": {view.name: encode_array(view, step) for view in variant.arrays},
                    "inv": invariants,
                    "cpp": cpp_map.get(step.line),
                    "ret": step.returned,
                    "value": to_jsonable(step.return_value) if step.returned else None,
                    "error": step.error,
                },
                keep={"line", "next", "vars"} | ({"value"} if step.returned else set()),
            )
        )

    error = (
        None if recording.error is None else f"{type(recording.error).__name__}: {recording.error}"
    )
    return {
        "steps": encoded,
        "result": to_jsonable(recording.result),
        "expected": to_jsonable(expected),
        "checks": {
            "matchesReference": recording.error is None and recording.result == expected,
            "matchesUntraced": recording.error is None and recording.result == untraced,
            "flowConsistent": all(step.flow_consistent for step in steps),
            "invariantsHold": all(
                item["ok"] is not False for step in encoded for item in step.get("inv", [])
            ),
        },
        "truncated": recording.truncated,
        "error": error,
    }


def encode_case(case: Case) -> Dict[str, Any]:
    """
    Encodes a preset case's metadata.

    Parameters
    ----------
    case : Case
        The preset input.

    Returns
    -------
    Dict[str, Any]
        The case fields plus a readable rendering of its arguments.
    """
    return {
        "key": case.key,
        "label": case.label,
        "kind": case.kind,
        "description": case.description,
        "args": {name: to_jsonable(value) for name, value in case.args.items()},
    }


def runtime_files(context: ProblemContext) -> Dict[str, str]:
    """
    Collects the Python files Pyodide needs to trace custom inputs in the browser.

    Parameters
    ----------
    context : ProblemContext
        The loaded problem.

    Returns
    -------
    Dict[str, str]
        Repository-relative paths mapped to file contents.
    """
    paths = sorted(TRACER_DIR.glob("*.py")) + [context.spec_path, context.solution_path]
    if context.spec.cpp is not None:
        # The C++ source is needed to resolve the Python-to-C++ line mapping for custom traces
        paths.append(context.cpp_path)
    return {
        path.relative_to(REPO_ROOT).as_posix(): path.read_text(encoding="utf-8") for path in paths
    }


def build_bundle(spec_path: Path) -> Dict[str, Any]:
    """
    Builds the complete data bundle for one problem.

    Parameters
    ----------
    spec_path : Path
        The path of the spec file.

    Returns
    -------
    Dict[str, Any]
        Problem metadata, source code, every variant's preset traces, and the runtime files for
        custom input.
    """
    context = ProblemContext(spec_path)
    spec = context.spec
    first_source = next(iter(context.sources.values()))
    variants = []
    for variant in spec.variants:
        source = context.sources[variant.key]
        variants.append(
            {
                "key": variant.key,
                "label": variant.label,
                "summary": variant.summary,
                "first": source.first,
                "last": source.last,
                "arrays": [
                    {
                        "name": view.name,
                        "caption": view.caption,
                        "legend": dict(view.legend),
                        "pointers": [
                            {"var": var, "label": label} for var, label in view.pointers.items()
                        ],
                    }
                    for view in variant.arrays
                ],
                "invariants": [invariant.text for invariant in variant.invariants],
                "hasCpp": bool(variant.cpp_lines),
                "traces": {
                    case.key: trace_variant(context, variant, case.args) for case in spec.cases
                },
            }
        )
    cpp = None
    if context.cpp_lines is not None and context.cpp_span is not None:
        cpp = {
            "path": context.cpp_path.relative_to(REPO_ROOT).as_posix(),
            "lines": context.cpp_lines,
            "first": context.cpp_span[0],
            "last": context.cpp_span[1],
        }
    return {
        "schema": SCHEMA_VERSION,
        "problem": {
            "key": spec.key,
            "title": spec.title,
            "pattern": spec.pattern,
            "statement": spec.statement,
        },
        "python": {
            "path": context.solution_path.relative_to(REPO_ROOT).as_posix(),
            "lines": list(first_source.file_lines),
        },
        "cpp": cpp,
        "variants": variants,
        "cases": [encode_case(case) for case in spec.cases],
        "input": {"example": spec.input_example, "hint": spec.input_hint},
        "runtime": {
            "python": f"{sys.version_info.major}.{sys.version_info.minor}",
            "spec": context.spec_path.relative_to(REPO_ROOT).as_posix(),
            "files": runtime_files(context),
        },
    }


def trace_custom(spec_relpath: str, text: str) -> str:
    """
    Traces every variant on custom input text; this is the Pyodide entry point.

    Parameters
    ----------
    spec_relpath : str
        The spec file path relative to the repository root.
    text : str
        The raw custom input.

    Returns
    -------
    str
        JSON with either an `error` message or the parsed `args` and a trace per variant.
    """
    context = ProblemContext(REPO_ROOT / spec_relpath)
    try:
        args = context.spec.parse_input(text)
    except ValueError as exc:
        return json.dumps({"error": str(exc)})
    traces = {
        variant.key: trace_variant(context, variant, args) for variant in context.spec.variants
    }
    return json.dumps(
        {"args": {name: to_jsonable(value) for name, value in args.items()}, "traces": traces}
    )

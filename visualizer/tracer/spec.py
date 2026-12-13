"""
Declarative description of a visualized problem.

A spec names the solution file and functions to trace, the inputs to run, how to draw the
interesting variables, what to say about each line, and which invariants must hold. It never
re-implements the algorithm; every value the player shows comes from the traced execution.
"""

import ast
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any, Dict, List, Optional

from .source import Anchor

State = Mapping[str, Any]


@dataclass(frozen=True)
class Case:
    """
    One preset input.

    Attributes
    ----------
    key : str
        A stable identifier used in URLs and bundle keys.
    label : str
        A short name shown on the case selector.
    kind : str
        One of `normal`, `boundary`, or `edge`.
    args : Mapping[str, Any]
        Keyword arguments for the variant's call function.
    description : str
        Which execution path this input exercises and why it is interesting.
    """

    key: str
    label: str
    kind: str
    args: Mapping[str, Any]
    description: str


@dataclass(frozen=True)
class ArrayView:
    """
    How to draw one sequence variable.

    Attributes
    ----------
    name : str
        The local variable holding the sequence.
    pointers : Mapping[str, str]
        Integer index variables to draw on this sequence, mapped to their display labels; for
        example `{"left_index": "L", "right_index": "R"}`.
    regions : Optional[Callable[[State], Mapping[str, Iterable[int]]]]
        Computes named groups of positions from the state after a step. The player styles
        `active` (the range still being worked on, drawn with a band), `settled` (final), and
        `muted` (consumed and no longer relevant) positions.
    legend : Mapping[str, str]
        Human-readable meaning of each region for this sequence.
    caption : str
        A one-line description shown next to the sequence name.
    """

    name: str
    pointers: Mapping[str, str] = field(default_factory=dict)
    regions: Optional[Callable[[State], Mapping[str, Iterable[int]]]] = None
    legend: Mapping[str, str] = field(default_factory=dict)
    caption: str = ""


@dataclass(frozen=True)
class Invariant:
    """
    A property of the state that must hold at every checkpoint.

    Attributes
    ----------
    text : str
        The property in words.
    check : Callable[[State], Optional[bool]]
        Evaluates the property; returning None means it does not apply yet.
    """

    text: str
    check: Callable[[State], Optional[bool]]


@dataclass(frozen=True)
class StepContext:
    """
    What a note function sees when explaining one executed line.

    Attributes
    ----------
    before : State
        Local variables before the line executed.
    after : State
        Local variables after the line executed.
    condition : Optional[bool]
        The evaluated condition for branch and loop lines.
    flow : Optional[str]
        The control flow outcome, such as `enter`, `skip`, `iterate`, or `exhausted`.
    args : State
        The original call arguments.
    """

    before: State
    after: State
    condition: Optional[bool]
    flow: Optional[str]
    args: State


Note = Callable[[StepContext], Optional[str]]


@dataclass(frozen=True)
class Variant:
    """
    One traced implementation of the problem.

    Attributes
    ----------
    key : str
        A stable identifier.
    label : str
        A short name for the variant selector.
    qualname : str
        The dotted function name inside the solution module.
    call : Callable[[ModuleType, State], Any]
        Invokes the function with a case's arguments and returns the output to verify. For
        in-place solutions this returns the mutated argument.
    summary : str
        One or two sentences on how this variant differs from the others.
    arrays : Sequence[ArrayView]
        Sequences to draw, in display order.
    notes : Mapping[Anchor, Note]
        Explanations keyed by a source anchor; see `source.resolve_anchor`.
    invariants : Sequence[Invariant]
        Properties checked at every checkpoint.
    checkpoints : Sequence[Anchor]
        Anchors of lines whose before-state is checked against the invariants, usually the
        loop header and the return statement.
    cpp_lines : Mapping[Anchor, str]
        Python anchors mapped to anchors in the C++ source, for the mirrored C++ highlight.
    """

    key: str
    label: str
    qualname: str
    call: Callable[[ModuleType, State], Any]
    summary: str
    arrays: Sequence[ArrayView] = ()
    notes: Mapping[Anchor, Note] = field(default_factory=dict)
    invariants: Sequence[Invariant] = ()
    checkpoints: Sequence[Anchor] = ()
    cpp_lines: Mapping[Anchor, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CppSource:
    """
    The C++ counterpart shown beside the Python code.

    Attributes
    ----------
    path : str
        The source file, relative to the spec file.
    signature : str
        An anchor on the function's signature line; the displayed range runs from that line to
        the matching closing brace.
    """

    path: str
    signature: str


@dataclass(frozen=True)
class CppCheck:
    """
    How to run the C++ solution for differential testing against the reference oracle.

    Attributes
    ----------
    harness : str
        A `main` that reads one input per stdin line and prints one output per line, relative
        to the spec file. It is compiled together with the C++ solution source.
    encode : Callable[[State], str]
        Formats a case's arguments as one input line.
    decode : Callable[[str], Any]
        Parses one output line into a value comparable with the reference result.
    """

    harness: str
    encode: Callable[[State], str]
    decode: Callable[[str], Any]


@dataclass(frozen=True)
class ProblemSpec:
    """
    Everything needed to build and run one problem's visualization.

    Attributes
    ----------
    key : str
        The output file stem, such as `sorted_squares`.
    title : str
        The problem title.
    pattern : str
        The algorithmic pattern, such as `Two pointers`.
    statement : str
        The problem statement in one or two sentences.
    solution : str
        The Python solution file, relative to the spec file.
    variants : Sequence[Variant]
        The implementations to trace.
    cases : Sequence[Case]
        Preset inputs.
    reference : Callable[[State], Any]
        An obviously correct oracle used to verify every traced output.
    parse_input : Callable[[str], Dict[str, Any]]
        Parses and validates custom input text, raising ValueError with a readable message.
    input_example : str
        Example custom input text.
    input_hint : str
        What custom input looks like and which constraints apply.
    cpp : Optional[CppSource]
        The C++ counterpart, if any.
    random_args : Optional[Callable[[random.Random], Dict[str, Any]]]
        Generates a random valid input; the test suite fuzzes every variant with it.
    cpp_check : Optional[CppCheck]
        Enables the C++ differential test.
    max_events : int
        The trace event limit per call, which bounds custom inputs.
    """

    key: str
    title: str
    pattern: str
    statement: str
    solution: str
    variants: Sequence[Variant]
    cases: Sequence[Case]
    reference: Callable[[State], Any]
    parse_input: Callable[[str], Dict[str, Any]]
    input_example: str
    input_hint: str
    cpp: Optional[CppSource] = None
    random_args: Optional[Callable[[random.Random], Dict[str, Any]]] = None
    cpp_check: Optional[CppCheck] = None
    max_events: int = 4000


def parse_int_list(
    text: str,
    name: str,
    min_len: int = 0,
    max_len: int = 20,
    bound: int = 10_000,
    non_decreasing: bool = False,
) -> List[int]:
    """
    Parses a Python-style list of integers from custom input text.

    Parameters
    ----------
    text : str
        Text such as `[-4, -1, 0, 3, 10]`; the surrounding brackets are optional.
    name : str
        The argument name, used in error messages.
    min_len : int, optional
        The minimum allowed length (default is 0).
    max_len : int, optional
        The maximum allowed length (default is 20); longer inputs produce traces too long to study.
    bound : int, optional
        The maximum absolute value of each element (default is 10000).
    non_decreasing : bool, optional
        Whether the list must already be sorted (default is False).

    Returns
    -------
    List[int]
        The parsed integers.

    Raises
    ------
    ValueError
        If the text is not a list of integers or violates a constraint.
    """
    stripped = text.strip()
    if not stripped.startswith("["):
        stripped = f"[{stripped}]"
    try:
        value = ast.literal_eval(stripped)
    except (ValueError, SyntaxError) as exc:
        raise ValueError(f"The {name} input must be a list of integers like [1, 2, 3]") from exc
    if not isinstance(value, list) or not all(
        isinstance(item, int) and not isinstance(item, bool) for item in value
    ):
        raise ValueError(f"The {name} input must contain integers only")
    if not min_len <= len(value) <= max_len:
        raise ValueError(
            f"The {name} input must have {min_len} to {max_len} elements; got {len(value)}"
        )
    if any(abs(item) > bound for item in value):
        raise ValueError(f"Each element of {name} must be between -{bound} and {bound}")
    if non_decreasing and any(left > right for left, right in zip(value, value[1:])):
        raise ValueError(f"The {name} input must be sorted in non-decreasing order")
    return value

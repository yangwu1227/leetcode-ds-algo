"""
Conversion of raw trace events into self-describing execution steps.

A step means "the line `line` just executed". It carries the variables before and after that
line, the evaluated condition and the branch Python actually took, the sequence cells read and
written, and the line that runs next. Step 0 is the call itself and shows the arguments.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .evaluate import (
    SEQUENCE_TYPES,
    Accesses,
    Scope,
    collect_accesses,
    collect_method_calls,
    explain_condition,
    resolve_edit,
)
from .recorder import Recording
from .source import FunctionSource, LineInfo


@dataclass
class Step:
    """
    One executed line together with everything the player needs to explain it.

    Attributes
    ----------
    index : int
        The position of this step in the trace.
    line : int
        The line that just executed; for step 0 this is the `def` line.
    next_line : Optional[int]
        The line that executes next, or None after the function returns.
    before : Dict[str, Any]
        Local variables before the line executed.
    after : Dict[str, Any]
        Local variables after the line executed.
    changed : List[str]
        Variables that were created or whose value changed.
    cells : Dict[str, List[int]]
        Positions whose value changed per sequence variable.
    edits : Dict[str, Dict[str, Any]]
        Verified structural edits per sequence, such as an insert that shifted later elements.
    accesses : Accesses
        Cells read and written by the line.
    condition : Optional[Dict[str, Any]]
        The evaluated condition for `if`, `elif`, and `while` lines.
    flow : Optional[str]
        The control flow outcome: `enter`, `skip`, `exit`, `iterate`, `exhausted`, or `return`.
    flow_consistent : bool
        False when the evaluated condition disagrees with the branch Python actually took,
        which would indicate a tracer bug or a condition with side effects.
    returned : bool
        True for the step that ends the call.
    return_value : Any
        The function's return value on the final step.
    error : Optional[str]
        The exception message if this line raised.
    """

    index: int
    line: int
    next_line: Optional[int]
    before: Dict[str, Any]
    after: Dict[str, Any]
    changed: List[str]
    cells: Dict[str, List[int]]
    accesses: Accesses
    edits: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    condition: Optional[Dict[str, Any]] = None
    flow: Optional[str] = None
    flow_consistent: bool = True
    returned: bool = False
    return_value: Any = None
    error: Optional[str] = None


def values_differ(old: Any, new: Any) -> bool:
    """
    Compares two snapshot values, treating a type change as a difference.

    Parameters
    ----------
    old : Any
        The earlier value.
    new : Any
        The later value.

    Returns
    -------
    bool
        True if the values differ in type or by equality.
    """
    if type(old) is not type(new):
        return True
    try:
        return bool(old != new)
    except Exception:
        return repr(old) != repr(new)


def changed_cells(old: Any, new: Any) -> List[int]:
    """
    Lists the positions where two sequences differ.

    Parameters
    ----------
    old : Any
        The earlier sequence.
    new : Any
        The later sequence.

    Returns
    -------
    List[int]
        Positions in the later sequence whose value differs or that did not exist before. For
        `result.insert(0, x)` every position shifts, so every position is reported; that is
        the honest cost of the operation.
    """
    if not isinstance(old, SEQUENCE_TYPES) or not isinstance(new, SEQUENCE_TYPES):
        return []
    return [
        index
        for index in range(len(new))
        if index >= len(old) or values_differ(old[index], new[index])
    ]


def in_range(line: Optional[int], span: Optional[tuple]) -> bool:
    """
    Checks whether a line falls inside an inclusive range.

    Parameters
    ----------
    line : Optional[int]
        The line to test.
    span : Optional[tuple]
        An inclusive `(first, last)` range.

    Returns
    -------
    bool
        True if both are present and the line lies within the range.
    """
    return line is not None and span is not None and span[0] <= line <= span[1]


def resolve_flow(info: LineInfo, condition: Optional[Dict[str, Any]], next_line: Optional[int]):
    """
    Determines which way control flow went after a line, and whether that agrees with the
    condition's evaluated value.

    Parameters
    ----------
    info : LineInfo
        The executed line's structure.
    condition : Optional[Dict[str, Any]]
        The evaluated condition, if the line has one.
    next_line : Optional[int]
        The line that actually executed next.

    Returns
    -------
    Tuple[Optional[str], bool]
        The flow label and a consistency flag.
    """
    entered = in_range(next_line, info.body)
    if info.kind in ("if", "while"):
        if info.kind == "if":
            flow = "enter" if entered else "skip"
        else:
            flow = "enter" if entered else "exit"
        value = None if condition is None else condition["value"]
        consistent = value is None or value == entered
        return flow, consistent
    if info.kind == "for":
        return ("iterate" if entered else "exhausted"), True
    if info.kind == "return":
        return "return", True
    return None, True


def build_steps(
    recording: Recording, source: FunctionSource, global_vars: Mapping[str, Any]
) -> List[Step]:
    """
    Turns a recording into a list of explained steps.

    Parameters
    ----------
    recording : Recording
        The events captured by `record`.
    source : FunctionSource
        The analyzed source of the traced function.
    global_vars : Mapping[str, Any]
        The solution module's globals, used to evaluate conditions that call helpers such as
        `len` or `abs`.

    Returns
    -------
    List[Step]
        Step 0 for the call followed by one step per executed line.
    """
    events = recording.events
    if not events:
        return []
    file_text = "\n".join(source.file_lines)
    call_event = events[0]
    # Each line event's snapshot is the state before that line; the next snapshot is the state after
    executed = [event for event in events if event.kind == "line"]
    returned_event = next((event for event in events if event.kind == "return"), None)

    steps: List[Step] = [
        Step(
            index=0,
            line=source.first,
            next_line=executed[0].line if executed else None,
            before={},
            after=call_event.local_vars,
            changed=list(call_event.local_vars),
            cells={},
            accesses=Accesses(),
        )
    ]

    # Map each line event to the exception it raised, if the following event is an exception
    raised: Dict[int, str] = {}
    position_of_line = [position for position, event in enumerate(events) if event.kind == "line"]
    for order, position in enumerate(position_of_line):
        follower = events[position + 1] if position + 1 < len(events) else None
        if follower is not None and follower.kind == "exception":
            raised[order] = f"{type(follower.payload).__name__}: {follower.payload}"

    for order, event in enumerate(executed):
        following = executed[order + 1] if order + 1 < len(executed) else None
        after_event = following if following is not None else returned_event
        before = event.local_vars
        after = after_event.local_vars if after_event is not None else before
        next_line = following.line if following is not None else None
        info = source.lines.get(event.line)

        scope = Scope(copy.deepcopy(before), global_vars)
        accesses = Accesses()
        condition = None
        flow, consistent = None, True
        edits: Dict[str, Dict[str, Any]] = {}
        if info is not None:
            for expr in info.exprs:
                collect_accesses(expr, scope, accesses)
                for name, calls in collect_method_calls(expr, scope).items():
                    # Only a single edit per sequence is described; compound edits fall back to cell diffs
                    if len(calls) == 1 and name in after:
                        edit = resolve_edit(
                            calls[0][0], calls[0][1], before.get(name, []), after[name]
                        )
                        if edit is not None:
                            edits[name] = edit
            if info.test is not None:
                condition = explain_condition(info.test, scope, file_text)
            flow, consistent = resolve_flow(info, condition, next_line)

        cells = {
            name: positions
            for name, value in after.items()
            if name in before and (positions := changed_cells(before[name], value))
        }
        for name, edit in edits.items():
            # After an insert only the new cell holds a new value; the rest merely shifted
            cells[name] = [edit["at"]] if edit["op"] == "insert" else []

        is_last = following is None
        steps.append(
            Step(
                index=len(steps),
                line=event.line,
                next_line=next_line,
                before=before,
                after=after,
                changed=[
                    name
                    for name, value in after.items()
                    if name not in before or values_differ(before[name], value)
                ],
                cells=cells,
                accesses=accesses,
                edits=edits,
                condition=condition,
                flow=flow,
                flow_consistent=consistent,
                returned=is_last and returned_event is not None and recording.error is None,
                return_value=returned_event.payload if is_last and returned_event else None,
                error=raised.get(order),
            )
        )
    return steps

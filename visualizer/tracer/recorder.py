"""
Line-level recording of a single target function via `sys.settrace`.
"""

import copy
import sys
from collections.abc import Callable, Collection
from dataclasses import dataclass
from types import CodeType, FrameType
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class RawEvent:
    """
    One trace event emitted by the interpreter for the target frame.

    Attributes
    ----------
    kind : str
        One of `call`, `line`, `return`, or `exception`.
    line : int
        The source line number the frame was at when the event fired. For `line` events this is
        the line about to execute.
    local_vars : Dict[str, Any]
        A deep copy of the frame's local variables at the moment of the event.
    payload : Any
        The return value for `return` events, the exception for `exception` events, and None
        otherwise.
    """

    kind: str
    line: int
    local_vars: Dict[str, Any]
    payload: Any = None


class EventLimitExceeded(RuntimeError):
    """
    Raised inside the traced function when it emits more events than allowed.
    """


@dataclass(frozen=True)
class Recording:
    """
    The complete result of recording one call.

    Attributes
    ----------
    events : List[RawEvent]
        Events for the first activation of the target code object, in order.
    result : Any
        The value returned by the entry callable, or None if it raised.
    error : Optional[BaseException]
        The exception raised by the entry callable, if any.
    truncated : bool
        True when recording stopped because the event limit was reached.
    """

    events: List[RawEvent]
    result: Any
    error: Optional[BaseException]
    truncated: bool


def snapshot_locals(frame: FrameType, hidden: Collection[str]) -> Dict[str, Any]:
    """
    Deep copies the visible local variables of a frame.

    Parameters
    ----------
    frame : FrameType
        The frame whose locals are captured.
    hidden : Collection[str]
        Variable names to omit, such as `self`.

    Returns
    -------
    Dict[str, Any]
        A mapping from variable name to an independent copy of its value. Values that cannot be
        deep copied are stored as their `repr` string.
    """
    snapshot: Dict[str, Any] = {}
    for name, value in frame.f_locals.items():
        if name in hidden:
            continue
        try:
            snapshot[name] = copy.deepcopy(value)
        except Exception:
            snapshot[name] = repr(value)
    return snapshot


def record(
    entry: Callable[[], Any],
    target: CodeType,
    hidden: Collection[str] = ("self",),
    max_events: int = 5000,
) -> Recording:
    """
    Calls an entry callable and records every event of the target code object.

    The entry callable usually wraps the solution call, for example
    `lambda: Solution().sorted_squares_for(nums)`. Frames other than the first activation of
    `target` are ignored, so helper calls such as `abs` or `len` do not appear in the trace.

    Parameters
    ----------
    entry : Callable[[], Any]
        A zero-argument callable that eventually invokes the target function.
    target : CodeType
        The code object of the function to trace.
    hidden : Collection[str], optional
        Local variable names to exclude from snapshots (default is `("self",)`).
    max_events : int, optional
        The maximum number of events to record before aborting the call (default is 5000).
        This bounds runaway loops on custom inputs.

    Returns
    -------
    Recording
        The recorded events together with the call's result or error.
    """
    events: List[RawEvent] = []
    state: Dict[str, Any] = {"active": None, "done": False}

    def local_tracer(frame: FrameType, kind: str, arg: Any) -> Optional[Callable[..., Any]]:
        if frame is not state["active"]:
            return None
        if len(events) >= max_events:
            raise EventLimitExceeded(f"The trace exceeded {max_events} events")
        payload: Any = None
        if kind == "return":
            payload = copy.deepcopy(arg)
            state["done"] = True
        elif kind == "exception":
            payload = arg[1]
        events.append(RawEvent(kind, frame.f_lineno, snapshot_locals(frame, hidden), payload))
        return local_tracer

    def global_tracer(frame: FrameType, kind: str, arg: Any) -> Optional[Callable[..., Any]]:
        # Only the first activation is traced; recursion would need a frame-aware step model
        if kind != "call" or frame.f_code is not target or state["active"] is not None:
            return None
        if state["done"]:
            return None
        state["active"] = frame
        events.append(RawEvent("call", frame.f_lineno, snapshot_locals(frame, hidden)))
        return local_tracer

    previous = sys.gettrace()
    result: Any = None
    error: Optional[BaseException] = None
    sys.settrace(global_tracer)
    try:
        result = entry()
    except EventLimitExceeded as exc:
        error = exc
    except Exception as exc:
        error = exc
    finally:
        sys.settrace(previous)

    truncated = isinstance(error, EventLimitExceeded)
    return Recording(events=events, result=result, error=error, truncated=truncated)


def split_events(events: List[RawEvent]) -> Tuple[List[RawEvent], Optional[RawEvent]]:
    """
    Separates the line and exception events from the terminating return event.

    Parameters
    ----------
    events : List[RawEvent]
        Events produced by `record`.

    Returns
    -------
    Tuple[List[RawEvent], Optional[RawEvent]]
        The non-return events in order, and the return event if the frame returned.
    """
    body = [event for event in events if event.kind != "return"]
    returned = next((event for event in events if event.kind == "return"), None)
    return body, returned

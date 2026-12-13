"""
Post-hoc evaluation of expressions against recorded variable snapshots.

Everything here runs after the solution has finished, on deep copies of the snapshots, so
evaluating a condition or an index never influences the recorded execution.
"""

import ast
import math
from collections import deque
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

MISSING = object()
SEQUENCE_TYPES = (list, tuple, str, deque)


@dataclass
class Scope:
    """
    The names visible to an expression: the snapshot's locals over the module's globals.

    Attributes
    ----------
    local_vars : Dict[str, Any]
        A private copy of the snapshot's local variables.
    global_vars : Mapping[str, Any]
        The solution module's globals, which supply builtins and imported helpers.
    """

    local_vars: Dict[str, Any]
    global_vars: Mapping[str, Any]

    def eval(self, node: ast.expr) -> Any:
        """
        Evaluates an expression node in this scope.

        Parameters
        ----------
        node : ast.expr
            The expression to evaluate.

        Returns
        -------
        Any
            The value, or the `MISSING` sentinel if evaluation raised.
        """
        try:
            code = compile(ast.Expression(body=node), "<viz>", "eval")
            return eval(code, dict(self.global_vars), dict(self.local_vars))
        except Exception:
            return MISSING


@dataclass
class Accesses:
    """
    The sequence cells an executed line reads and writes.

    Attributes
    ----------
    reads : Dict[str, List[int]]
        Indices read per variable name, in first-seen order without duplicates.
    writes : Dict[str, List[int]]
        Indices assigned per variable name.
    """

    reads: Dict[str, List[int]] = field(default_factory=dict)
    writes: Dict[str, List[int]] = field(default_factory=dict)

    def add(self, kind: str, name: str, indices: List[int]) -> None:
        """
        Records indices under the given access kind.

        Parameters
        ----------
        kind : str
            Either `reads` or `writes`.
        name : str
            The sequence variable name.
        indices : List[int]
            Normalized, in-range indices.
        """
        bucket: MutableMapping[str, List[int]] = getattr(self, kind)
        existing = bucket.setdefault(name, [])
        existing.extend(index for index in indices if index not in existing)


def normalize_index(value: Any, length: int) -> Optional[int]:
    """
    Converts a Python index to a non-negative in-range position.

    Parameters
    ----------
    value : Any
        The evaluated index, which may be negative.
    length : int
        The sequence length.

    Returns
    -------
    Optional[int]
        The equivalent position, or None if the index is not an in-range integer.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    position = value + length if value < 0 else value
    return position if 0 <= position < length else None


def subscript_indices(node: ast.Subscript, scope: Scope) -> Tuple[Optional[str], List[int]]:
    """
    Resolves which positions a subscript expression touches.

    Parameters
    ----------
    node : ast.Subscript
        A subscript such as `nums[left_index]` or `arr1[arr1_index:]`.
    scope : Scope
        The scope holding the values before the line executed.

    Returns
    -------
    Tuple[Optional[str], List[int]]
        The variable name and touched positions; the name is None when the subscripted value
        is not a plain local sequence.
    """
    if not isinstance(node.value, ast.Name):
        return None, []
    name = node.value.id
    sequence = scope.local_vars.get(name, MISSING)
    if not isinstance(sequence, SEQUENCE_TYPES):
        return None, []
    length = len(sequence)
    if isinstance(node.slice, ast.Slice):
        bounds = [
            scope.eval(part) if part is not None else None
            for part in (node.slice.lower, node.slice.upper, node.slice.step)
        ]
        if any(bound is MISSING for bound in bounds):
            return name, []
        return name, list(range(length))[slice(*bounds)]
    position = normalize_index(scope.eval(node.slice), length)
    return name, [] if position is None else [position]


def collect_accesses(node: ast.AST, scope: Scope, accesses: Accesses) -> None:
    """
    Walks an expression or simple statement and records the cells it touches.

    Short-circuiting is respected: operands of `and`, `or`, and conditional expressions that
    Python would not evaluate are skipped. For example, in `i < len(s) and s[i] != " "` with
    `i == len(s)`, no read of `s[i]` is recorded.

    Parameters
    ----------
    node : ast.AST
        The node to walk.
    scope : Scope
        The scope holding the values before the line executed.
    accesses : Accesses
        The accumulator that receives reads and writes.
    """
    if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        # Comprehension bodies run in their own scope; their loop variables are not in the snapshot
        return
    if isinstance(node, ast.BoolOp):
        for value in node.values:
            collect_accesses(value, scope, accesses)
            result = scope.eval(value)
            if result is MISSING:
                return
            if isinstance(node.op, ast.And) and not result:
                return
            if isinstance(node.op, ast.Or) and result:
                return
        return
    if isinstance(node, ast.IfExp):
        collect_accesses(node.test, scope, accesses)
        test = scope.eval(node.test)
        if test is not MISSING:
            collect_accesses(node.body if test else node.orelse, scope, accesses)
        return
    if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Subscript):
        # An augmented assignment such as nums[i] += x both reads and writes the cell
        name, indices = subscript_indices(node.target, scope)
        if name is not None:
            accesses.add("reads", name, indices)
    if isinstance(node, ast.Subscript):
        name, indices = subscript_indices(node, scope)
        if name is not None:
            kind = "writes" if isinstance(node.ctx, (ast.Store, ast.Del)) else "reads"
            accesses.add(kind, name, indices)
    for child in ast.iter_child_nodes(node):
        collect_accesses(child, scope, accesses)


def short_repr(value: Any, limit: int = 48) -> str:
    """
    Formats a value compactly for display inside a condition.

    Parameters
    ----------
    value : Any
        The value to format.
    limit : int, optional
        The maximum number of characters before truncation (default is 48).

    Returns
    -------
    str
        The formatted value.
    """
    if value is MISSING:
        return "?"
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def substitute(node: ast.expr, scope: Scope, top: bool = True) -> str:
    """
    Rewrites a condition with operand values substituted for their expressions.

    Examples: `left_abs < right_abs` becomes `7 < 11`, and `i < len(s) and s[i] != " "` with
    `i == len(s)` becomes `5 < 5 and (not evaluated)` because the right operand short-circuits.

    Parameters
    ----------
    node : ast.expr
        The condition or one of its sub-expressions.
    scope : Scope
        The scope holding the values before the line executed.
    top : bool, optional
        Whether this is the outermost call; nested boolean groups get parentheses.

    Returns
    -------
    str
        The substituted condition.
    """
    if isinstance(node, ast.BoolOp):
        keyword = " and " if isinstance(node.op, ast.And) else " or "
        parts: List[str] = []
        stopped = False
        for value in node.values:
            if stopped:
                parts.append("(not evaluated)")
                continue
            parts.append(substitute(value, scope, top=False))
            result = scope.eval(value)
            if result is MISSING:
                stopped = True
            elif isinstance(node.op, ast.And) and not result:
                stopped = True
            elif isinstance(node.op, ast.Or) and result:
                stopped = True
        joined = keyword.join(parts)
        return joined if top else f"({joined})"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return "not " + substitute(node.operand, scope, top=False)
    if isinstance(node, ast.Compare):
        operands = [node.left, *node.comparators]
        texts = [short_repr(scope.eval(operand)) for operand in operands]
        pieces = [texts[0]]
        for op_node, text in zip(node.ops, texts[1:]):
            pieces.append(COMPARE_SYMBOLS.get(type(op_node), "?"))
            pieces.append(text)
        return " ".join(pieces)
    return short_repr(scope.eval(node))


COMPARE_SYMBOLS = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Is: "is",
    ast.IsNot: "is not",
    ast.In: "in",
    ast.NotIn: "not in",
}


def explain_condition(test: ast.expr, scope: Scope, source: str) -> Dict[str, Any]:
    """
    Evaluates a branch or loop condition and describes how its value arose.

    Parameters
    ----------
    test : ast.expr
        The condition expression.
    scope : Scope
        The scope holding the values before the line executed.
    source : str
        The full file source.

    Returns
    -------
    Dict[str, Any]
        The keys are `src` (the condition text), `subst` (the condition with values
        substituted), and `value` (the boolean outcome, or None if evaluation failed).
    """
    value = scope.eval(test)
    return {
        "src": ast.get_source_segment(source, test),
        "subst": substitute(test, scope),
        "value": None if value is MISSING else bool(value),
    }


def to_jsonable(value: Any) -> Any:
    """
    Converts a snapshot value into JSON-compatible data.

    Parameters
    ----------
    value : Any
        Any value captured from the traced frame.

    Returns
    -------
    Any
        Primitives pass through; sequences become lists, sets become sorted lists, mappings get
        string keys, non-finite floats become strings, and anything else becomes its `repr`.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else repr(value)
    if isinstance(value, (list, tuple, deque)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        try:
            return [to_jsonable(item) for item in sorted(value)]
        except TypeError:
            return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    return repr(value)


EDIT_METHODS = {"append", "appendleft", "insert", "pop", "popleft"}


def collect_method_calls(node: ast.AST, scope: Scope) -> Dict[str, List[Tuple[str, List[Any]]]]:
    """
    Finds calls to sequence-editing methods such as `result.insert(0, x)` or `nums.pop(i)`.

    Parameters
    ----------
    node : ast.AST
        The executed line's statement or header expression.
    scope : Scope
        The scope holding the values before the line executed.

    Returns
    -------
    Dict[str, List[Tuple[str, List[Any]]]]
        For each local sequence name, the edit methods called on it with their evaluated
        positional arguments, in source order.
    """
    calls: Dict[str, List[Tuple[str, List[Any]]]] = {}
    for child in ast.walk(node):
        if not (
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and isinstance(child.func.value, ast.Name)
            and child.func.attr in EDIT_METHODS
        ):
            continue
        name = child.func.value.id
        if not isinstance(scope.local_vars.get(name), (list, deque)):
            continue
        calls.setdefault(name, []).append(
            (child.func.attr, [scope.eval(arg) for arg in child.args])
        )
    return calls


def resolve_edit(method: str, args: List[Any], old: Any, new: Any) -> Optional[Dict[str, Any]]:
    """
    Describes a single structural edit and verifies it against the recorded states.

    Parameters
    ----------
    method : str
        The method called, such as `insert` or `pop`.
    args : List[Any]
        The evaluated positional arguments.
    old : Any
        The sequence before the line.
    new : Any
        The sequence after the line.

    Returns
    -------
    Optional[Dict[str, Any]]
        `{"op": "insert" | "remove", "at": position, "shifted": count}` where `shifted` counts
        the elements that moved one slot; None if the edit cannot be confirmed by replaying it.
    """
    old_list, new_list = list(old), list(new)
    if method in ("append", "appendleft", "insert"):
        if len(new_list) != len(old_list) + 1:
            return None
        if method == "append":
            at: Any = len(old_list)
        elif method == "appendleft":
            at = 0
        else:
            raw = args[0] if args else MISSING
            if isinstance(raw, bool) or not isinstance(raw, int):
                return None
            # The insert method clamps out-of-range positions instead of raising
            at = max(0, min(len(old_list), raw + len(old_list) if raw < 0 else raw))
        if old_list[:at] + [new_list[at]] + old_list[at:] != new_list:
            return None
        return {"op": "insert", "at": at, "shifted": len(old_list) - at}
    if len(new_list) != len(old_list) - 1:
        return None
    if method == "popleft":
        at = 0
    else:
        raw = args[0] if args else -1
        at = normalize_index(raw, len(old_list))
        if at is None:
            return None
    if old_list[:at] + old_list[at + 1 :] != new_list:
        return None
    return {"op": "remove", "at": at, "shifted": len(new_list) - at}

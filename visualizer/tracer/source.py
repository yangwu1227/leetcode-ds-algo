"""
Static analysis of a solution function's source code.

The analysis maps each line number to the statement that starts on it, records the control
flow structure (branch and loop bodies), and resolves human-readable anchors to line numbers.
"""

import ast
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union

SIMPLE_STATEMENTS = (
    ast.Assign,
    ast.AugAssign,
    ast.AnnAssign,
    ast.Expr,
    ast.Return,
    ast.Delete,
    ast.Raise,
    ast.Assert,
    ast.Pass,
    ast.Break,
    ast.Continue,
)


@dataclass(frozen=True)
class LineInfo:
    """
    Structural facts about the statement that starts on one source line.

    Attributes
    ----------
    kind : str
        One of `if`, `while`, `for`, `return`, or `stmt`.
    exprs : Tuple[ast.AST, ...]
        The expressions evaluated when this line executes. For compound statements this is only
        the header (the test or the iterable), never the body.
    test : Optional[ast.expr]
        The condition for `if`, `elif`, and `while` lines.
    target : Optional[ast.expr]
        The loop variable target for `for` lines.
    body : Optional[Tuple[int, int]]
        The first and last line of the body for compound statements. For `if` lines this
        excludes the `elif` and `else` branches.
    """

    kind: str
    exprs: Tuple[ast.AST, ...]
    test: Optional[ast.expr] = None
    target: Optional[ast.expr] = None
    body: Optional[Tuple[int, int]] = None


@dataclass(frozen=True)
class FunctionSource:
    """
    The analyzed source of one function inside a solution file.

    Attributes
    ----------
    path : str
        The path of the solution file.
    qualname : str
        The dotted name of the function inside the module, such as `Solution.sorted_squares_for`.
    first : int
        The first line of the function including decorators.
    last : int
        The last line of the function.
    file_lines : Tuple[str, ...]
        Every line of the solution file without trailing newlines; index 0 holds line 1.
    lines : Dict[int, LineInfo]
        Structural information keyed by line number.
    """

    path: str
    qualname: str
    first: int
    last: int
    file_lines: Tuple[str, ...]
    lines: Dict[int, LineInfo]

    def text(self, line: int) -> str:
        """
        Returns the stripped source text of a line.

        Parameters
        ----------
        line : int
            A one-based line number.

        Returns
        -------
        str
            The line's text without surrounding whitespace.
        """
        return self.file_lines[line - 1].strip()

    def resolve_anchor(self, anchor: "Anchor") -> int:
        """
        Finds the line inside the function identified by an anchor.

        Anchors make specs robust to edits that shift line numbers; a spec refers to
        `if left_abs < right_abs` instead of line 86.

        Parameters
        ----------
        anchor : Anchor
            A substring that occurs on exactly one line of the function, or a
            `(substring, occurrence)` pair.

        Returns
        -------
        int
            The matching line number.

        Raises
        ------
        ValueError
            If the anchor does not identify exactly one line.
        """
        return resolve_anchor(self.file_lines, self.first, self.last, anchor, self.path)


Anchor = Union[str, Tuple[str, int]]


def resolve_anchor(
    file_lines: Tuple[str, ...], first: int, last: int, anchor: Anchor, path: str
) -> int:
    """
    Finds the line in a line range identified by an anchor.

    A plain string anchor must occur on exactly one line. A `(text, occurrence)` pair selects
    the n-th line (one-based) containing the text, which disambiguates repeated statements such
    as `left_index += 1` appearing in two branches.

    Parameters
    ----------
    file_lines : Tuple[str, ...]
        All lines of a file; index 0 holds line 1.
    first : int
        The first line of the search range (inclusive).
    last : int
        The last line of the search range (inclusive).
    anchor : Anchor
        The substring, or the substring and its occurrence number.
    path : str
        The file path, used in error messages only.

    Returns
    -------
    int
        The matching line number.

    Raises
    ------
    ValueError
        If a plain anchor matches zero or several lines, or the requested occurrence does not exist.
    """
    text, occurrence = (anchor, 0) if isinstance(anchor, str) else anchor
    matches = [n for n in range(first, last + 1) if text in file_lines[n - 1]]
    if occurrence == 0:
        if len(matches) != 1:
            raise ValueError(
                f"The anchor {text!r} must match exactly one line in {path}:{first}-{last}; "
                f"matched lines {matches}"
            )
        return matches[0]
    if not 1 <= occurrence <= len(matches):
        raise ValueError(
            f"The anchor {text!r} has no occurrence {occurrence} in {path}:{first}-{last}; "
            f"matched lines {matches}"
        )
    return matches[occurrence - 1]


def find_function(tree: ast.Module, qualname: str) -> ast.FunctionDef:
    """
    Locates a function definition by its dotted qualified name.

    Parameters
    ----------
    tree : ast.Module
        The parsed module.
    qualname : str
        A dotted path such as `Solution.sorted_squares_for` or `check_for_target`.

    Returns
    -------
    ast.FunctionDef
        The matching definition.

    Raises
    ------
    LookupError
        If any component of the path does not exist.
    """
    body: List[ast.stmt] = tree.body
    node: Optional[ast.AST] = None
    for part in qualname.split("."):
        node = next(
            (
                child
                for child in body
                if isinstance(child, (ast.ClassDef, ast.FunctionDef)) and child.name == part
            ),
            None,
        )
        if node is None:
            raise LookupError(f"The definition {qualname!r} does not exist; missing {part!r}")
        body = node.body
    if not isinstance(node, ast.FunctionDef):
        raise LookupError(f"The definition {qualname!r} is not a function")
    return node


def block_range(block: List[ast.stmt]) -> Tuple[int, int]:
    """
    Returns the first and last line spanned by a list of statements.

    Parameters
    ----------
    block : List[ast.stmt]
        A non-empty statement list such as an `if` body.

    Returns
    -------
    Tuple[int, int]
        The inclusive line range.
    """
    last = max(getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno for stmt in block)
    return block[0].lineno, last


def describe_statement(stmt: ast.stmt) -> Optional[LineInfo]:
    """
    Builds the line information for one statement.

    Parameters
    ----------
    stmt : ast.stmt
        Any statement inside the analyzed function.

    Returns
    -------
    Optional[LineInfo]
        The line information, or None for statements the player does not annotate.
    """
    if isinstance(stmt, ast.If):
        return LineInfo("if", (stmt.test,), test=stmt.test, body=block_range(stmt.body))
    if isinstance(stmt, ast.While):
        return LineInfo("while", (stmt.test,), test=stmt.test, body=block_range(stmt.body))
    if isinstance(stmt, ast.For):
        return LineInfo(
            "for", (stmt.target, stmt.iter), target=stmt.target, body=block_range(stmt.body)
        )
    if isinstance(stmt, ast.Return):
        return LineInfo("return", (stmt,))
    if isinstance(stmt, SIMPLE_STATEMENTS):
        return LineInfo("stmt", (stmt,))
    return None


def analyze_function(path: str, qualname: str) -> FunctionSource:
    """
    Parses a solution file and analyzes one of its functions.

    Parameters
    ----------
    path : str
        The path of the solution file.
    qualname : str
        The dotted name of the function inside the module.

    Returns
    -------
    FunctionSource
        The analyzed function.
    """
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    tree = ast.parse(text, filename=path)
    func = find_function(tree, qualname)
    first = min([func.lineno] + [decorator.lineno for decorator in func.decorator_list])
    last = func.end_lineno or func.lineno

    lines: Dict[int, LineInfo] = {}
    for node in ast.walk(func):
        if node is func or not isinstance(node, ast.stmt):
            continue
        info = describe_statement(node)
        # The first statement on a line wins; one statement per line is the norm here
        if info is not None and node.lineno not in lines:
            lines[node.lineno] = info

    return FunctionSource(
        path=path,
        qualname=qualname,
        first=first,
        last=last,
        file_lines=tuple(text.splitlines()),
        lines=lines,
    )

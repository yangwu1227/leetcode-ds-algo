"""
Visualization spec for Squares of a Sorted Array (LeetCode 977).

Both Python variants in `python3/sorted_squares.py` are traced unmodified. The fill-from-back
variant mirrors `c++/sorted_squares/sorted_squares.cpp` statement for statement.
"""

import random
from collections.abc import Mapping, Sequence
from typing import Any, Dict, List, Optional

from visualizer.tracer.spec import (
    ArrayView,
    Case,
    CppCheck,
    CppSource,
    Invariant,
    ProblemSpec,
    StepContext,
    Variant,
    parse_int_list,
)

State = Mapping[str, Any]


def bounds(state: State) -> Optional[tuple]:
    """
    Returns the pointer pair and input when both pointers exist.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Optional[tuple]
        The tuple `(nums, left, right)`, or None before both pointers are assigned.
    """
    if "left_index" not in state or "right_index" not in state:
        return None
    return state["nums"], state["left_index"], state["right_index"]


def unplaced(state: State) -> List[int]:
    """
    Lists the values still inside the two-pointer window `nums[L..R]`.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    List[int]
        The unplaced values, or an empty list before the pointers exist.
    """
    found = bounds(state)
    if found is None:
        return []
    nums, left, right = found
    return list(nums[left : right + 1])


def placed_squares(state: State) -> List[int]:
    """
    Computes the sorted squares of every value outside the window `nums[L..R]`.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    List[int]
        The squares that must already be in `result`, in sorted order.
    """
    found = bounds(state)
    if found is None:
        return []
    nums, left, right = found
    return sorted(value * value for value in list(nums[:left]) + list(nums[right + 1 :]))


def placed_dominate(state: State) -> Optional[bool]:
    """
    Checks that every placed square is at least every unplaced square.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Optional[bool]
        The check result, or None when either group is empty.
    """
    placed, rest = placed_squares(state), unplaced(state)
    if not placed or not rest:
        return None
    return min(placed) >= max(value * value for value in rest)


def max_at_an_end(state: State) -> Optional[bool]:
    """
    Checks that the largest unplaced square sits at `nums[L]` or `nums[R]`.

    This is the property sortedness buys us and the reason two pointers suffice.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Optional[bool]
        The check result, or None when the window is empty.
    """
    rest = unplaced(state)
    if not rest:
        return None
    return max(value * value for value in rest) == max(rest[0] ** 2, rest[-1] ** 2)


def suffix_is_placed(state: State) -> Optional[bool]:
    """
    Checks the fill-from-back invariant: the last `L + (n - 1 - R)` slots hold the placed squares.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Optional[bool]
        The check result, or None before `result` exists.
    """
    found = bounds(state)
    if found is None or "result" not in state:
        return None
    nums, left, right = found
    count = left + (len(nums) - 1 - right)
    result = state["result"]
    return list(result[len(result) - count :]) == placed_squares(state)


def prefix_is_placed(state: State) -> Optional[bool]:
    """
    Checks the prepend invariant: `result` is exactly the sorted squares placed so far.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Optional[bool]
        The check result, or None before `result` exists.
    """
    if bounds(state) is None or "result" not in state:
        return None
    return list(state["result"]) == placed_squares(state)


def window_regions(state: State) -> Dict[str, Sequence[int]]:
    """
    Shades `nums`: the window `[L, R]` is active and everything outside it is consumed.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Dict[str, Sequence[int]]
        Region names mapped to positions.
    """
    found = bounds(state)
    if found is None:
        return {}
    nums, left, right = found
    active = range(max(left, 0), min(right, len(nums) - 1) + 1)
    return {"active": active, "muted": [k for k in range(len(nums)) if k not in active]}


def fill_regions(state: State) -> Dict[str, Sequence[int]]:
    """
    Shades `result` for the fill-from-back variant: slot `i` is active and slots after it are final.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Dict[str, Sequence[int]]
        Region names mapped to positions.
    """
    n = len(state["result"])
    found = bounds(state)
    if found is not None and found[1] > found[2]:
        return {"settled": range(n)}
    if "i" not in state:
        return {}
    return {"active": [state["i"]], "settled": range(state["i"] + 1, n)}


def prepend_regions(state: State) -> Dict[str, Sequence[int]]:
    """
    Shades `result` for the prepend variant: every element present is in final relative order.

    Parameters
    ----------
    state : State
        A variable snapshot.

    Returns
    -------
    Dict[str, Sequence[int]]
        Region names mapped to positions.
    """
    return {"settled": range(len(state["result"]))}


def describe_tie(left_abs: int, right_abs: int) -> str:
    """
    Explains why the else branch of the fill-from-back comparison ran.

    Parameters
    ----------
    left_abs : int
        The magnitude at the left pointer.
    right_abs : int
        The magnitude at the right pointer.

    Returns
    -------
    str
        The explanation.
    """
    if left_abs == right_abs:
        return (
            f"Tie: |nums[L]| = |nums[R]| = {left_abs}, so either end works. The else branch takes "
            "the left one; the right copy is placed in the next iteration."
        )
    return (
        f"|nums[L]| = {left_abs} > |nums[R]| = {right_abs}: the left end holds the larger "
        f"magnitude, so nums[L]² = {left_abs * left_abs} is the largest square still unplaced."
    )


def note_for_loop(ctx: StepContext) -> str:
    """
    Explains one evaluation of the `for` header in the fill-from-back variant.

    Parameters
    ----------
    ctx : StepContext
        The step being explained.

    Returns
    -------
    str
        The explanation.
    """
    if ctx.flow == "exhausted":
        return "The range is exhausted: all n slots were written exactly once, so the loop ends."
    i = ctx.after["i"]
    final = ctx.after["n"] - 1 - i
    if final == 0:
        return f"Slot i = {i} is the last slot; it receives the largest square of all."
    return (
        f"Slot i = {i} will receive the next-largest square. The {final} slot"
        f"{'' if final == 1 else 's'} to its right {'is' if final == 1 else 'are'} already final."
    )


def note_while_exit(ctx: StepContext) -> str:
    """
    Explains one evaluation of the `while` header in the prepend variant.

    Parameters
    ----------
    ctx : StepContext
        The step being explained.

    Returns
    -------
    str
        The explanation.
    """
    left, right = ctx.before["left_index"], ctx.before["right_index"]
    if ctx.flow == "enter":
        return f"L = {left} < R = {right}: at least two values are unplaced, so compare the ends."
    if left == right:
        return (
            "L == R: exactly one value remains. The loop requires two distinct pointers, so it "
            "stops here and the check after the loop places that last value."
        )
    return (
        "L > R: no values remain. Either the last comparison was a tie that consumed both "
        "pointers at once, or the input had fewer than two elements."
    )


def note_leftover(ctx: StepContext) -> str:
    """
    Explains the post-loop length check in the prepend variant.

    Parameters
    ----------
    ctx : StepContext
        The step being explained.

    Returns
    -------
    str
        The explanation.
    """
    placed, n = len(ctx.before["result"]), len(ctx.before["nums"])
    if ctx.condition:
        return (
            f"{placed} of {n} squares are placed, so exactly one value is left; this length test "
            "is an indirect way of asking whether L == R. Its square is the smallest, so it goes first."
        )
    if n == 0:
        return "The input is empty: len(nums) - 1 is -1, so nothing is inserted."
    return f"All {n} squares are already placed (L > R), so there is no leftover value."


def note_insert(side: str) -> Any:
    """
    Builds a note for a `result.insert(0, ...)` line.

    Parameters
    ----------
    side : str
        Which square is inserted: `left` or `right`.

    Returns
    -------
    Callable[[StepContext], str]
        The note function.
    """

    def note(ctx: StepContext) -> str:
        shifted = len(ctx.before["result"])
        value = ctx.before[f"{side}_squared"]
        return (
            f"Prepend {value}. list.insert(0, ...) shifts all {shifted} existing element"
            f"{'' if shifted == 1 else 's'} one slot right, which is why this variant is O(n²) overall."
        )

    return note


FILL_FROM_BACK = Variant(
    key="fill_from_back",
    label="Fill from back (for)",
    qualname="Solution.sorted_squares_for",
    call=lambda module, args: module.Solution().sorted_squares_for(args["nums"]),
    summary=(
        "Preallocates n slots and writes the largest remaining square into slot i, moving i "
        "from n - 1 down to 0. O(n) time; this is the variant the C++ code implements."
    ),
    arrays=(
        ArrayView(
            "nums",
            pointers={"left_index": "L", "right_index": "R"},
            regions=window_regions,
            legend={"active": "unplaced, nums[L..R]", "muted": "already squared and placed"},
            caption="input, sorted",
        ),
        ArrayView(
            "result",
            pointers={"i": "i"},
            regions=fill_regions,
            legend={"active": "slot i, gets the next-largest square", "settled": "final"},
            caption="output, filled right to left",
        ),
    ),
    notes={
        "left_index = 0": lambda ctx: (
            "L starts at the left end, where the most negative value (largest negative magnitude) sits."
        ),
        "right_index = len(nums) - 1": lambda ctx: (
            "R starts at the right end, the largest value. Because nums is sorted, the largest "
            "square must come from one of these two ends."
        ),
        "n = len(nums)": lambda ctx: f"There are n = {ctx.after['n']} slots to fill.",
        "result = [0] * n": lambda ctx: (
            "Preallocate n slots. Filling from the back means each write lands in its final "
            "position, so nothing ever shifts."
        ),
        "for i in range(n - 1, -1, -1)": note_for_loop,
        "left_abs = abs(nums[left_index])": lambda ctx: (
            f"|nums[L]| = |{ctx.before['nums'][ctx.before['left_index']]}| = {ctx.after['left_abs']}. "
            "Comparing magnitudes orders the squares without squaring yet."
        ),
        "right_abs = abs(nums[right_index])": lambda ctx: (
            f"|nums[R]| = |{ctx.before['nums'][ctx.before['right_index']]}| = {ctx.after['right_abs']}."
        ),
        "if left_abs < right_abs": lambda ctx: (
            f"|nums[L]| = {ctx.before['left_abs']} < |nums[R]| = {ctx.before['right_abs']}: the right "
            f"end holds the larger magnitude, so nums[R]² = {ctx.before['right_abs'] ** 2} is the "
            "largest square still unplaced."
            if ctx.condition
            else describe_tie(ctx.before["left_abs"], ctx.before["right_abs"])
        ),
        "right_index -= 1": lambda ctx: (
            f"R moves left to {ctx.after['right_index']}; nums[{ctx.before['right_index']}] is now consumed."
        ),
        "squares = right_abs**2": lambda ctx: f"squares = {ctx.before['right_abs']}² = {ctx.after['squares']}.",
        "left_index += 1": lambda ctx: (
            f"L moves right to {ctx.after['left_index']}; nums[{ctx.before['left_index']}] is now consumed."
        ),
        "squares = left_abs**2": lambda ctx: f"squares = {ctx.before['left_abs']}² = {ctx.after['squares']}.",
        "result[i] = squares": lambda ctx: (
            f"Write {ctx.before['squares']} into slot {ctx.before['i']}. "
            f"result[{ctx.before['i']}:] is now final and sorted."
        ),
        "return result": lambda ctx: "Every slot was written once, largest square first, so result is sorted.",
    },
    invariants=(
        Invariant(
            "The last L + (n - 1 - R) slots of result hold the squares of every value outside nums[L..R], sorted",
            suffix_is_placed,
        ),
        Invariant("Every placed square is at least every unplaced square", placed_dominate),
        Invariant("The largest unplaced square is at an end: nums[L]² or nums[R]²", max_at_an_end),
    ),
    checkpoints=("for i in range(n - 1, -1, -1)",),
    cpp_lines={
        "left_index = 0": "int leftIndex = 0, rightIndex = n - 1;",
        "right_index = len(nums) - 1": "int leftIndex = 0, rightIndex = n - 1;",
        "n = len(nums)": "int n = nums.size();",
        "result = [0] * n": "std::vector<int> result(n, 0);",
        "for i in range(n - 1, -1, -1)": "for (int i = n - 1; i >= 0; --i)",
        "left_abs = abs(nums[left_index])": "int leftAbs = std::abs(nums[leftIndex]);",
        "right_abs = abs(nums[right_index])": "int rightAbs = std::abs(nums[rightIndex]);",
        "if left_abs < right_abs": "if (leftAbs < rightAbs)",
        "right_index -= 1": "rightIndex--;",
        "squares = right_abs**2": "squares = rightAbs * rightAbs;",
        "left_index += 1": "leftIndex++;",
        "squares = left_abs**2": "squares = leftAbs * leftAbs;",
        "result[i] = squares": "result[i] = squares;",
        "return result": "return result;",
    },
)

PREPEND = Variant(
    key="prepend",
    label="Prepend (while)",
    qualname="Solution.sorted_squares_while",
    call=lambda module, args: module.Solution().sorted_squares_while(args["nums"]),
    summary=(
        "Grows result from the left with insert(0, ...), handles ties in a dedicated branch, "
        "and places a leftover middle value after the loop. Correct, but each insert shifts "
        "the whole list, so it is O(n²). Python only."
    ),
    arrays=(
        ArrayView(
            "nums",
            pointers={"left_index": "L", "right_index": "R"},
            regions=window_regions,
            legend={"active": "unplaced, nums[L..R]", "muted": "already squared and placed"},
            caption="input, sorted",
        ),
        ArrayView(
            "result",
            regions=prepend_regions,
            legend={"settled": "sorted; grows on the left"},
            caption="output, built by prepending",
        ),
    ),
    notes={
        "left_index = 0": lambda ctx: "L starts at the left end, the most negative value.",
        "right_index = len(nums) - 1": lambda ctx: "R starts at the right end, the largest value.",
        "result: List[int] = []": lambda ctx: (
            "Start empty and grow from the left. Squares are discovered largest first, so each "
            "new one belongs in front of everything found so far."
        ),
        "while left_index < right_index": note_while_exit,
        "left_squared = nums[left_index] ** 2": lambda ctx: (
            f"nums[L]² = {ctx.before['nums'][ctx.before['left_index']]}² = {ctx.after['left_squared']}."
        ),
        "right_squared = nums[right_index] ** 2": lambda ctx: (
            f"nums[R]² = {ctx.before['nums'][ctx.before['right_index']]}² = {ctx.after['right_squared']}."
        ),
        "if left_squared < right_squared": lambda ctx: (
            "The right square is larger, so it is the largest one left; prepend it."
            if ctx.condition
            else "The right square is not larger; check the other strict case next."
        ),
        ("result.insert(0, right_squared)", 1): note_insert("right"),
        ("right_index -= 1", 1): lambda ctx: f"R moves left to {ctx.after['right_index']}.",
        "elif right_squared < left_squared": lambda ctx: (
            "The left square is larger, so it is the largest one left; prepend it."
            if ctx.condition
            else (
                f"Neither is smaller: both squares equal {ctx.before['left_squared']}. "
                "Fall through to the tie branch."
            )
        ),
        ("result.insert(0, left_squared)", 1): note_insert("left"),
        ("left_index += 1", 1): lambda ctx: f"L moves right to {ctx.after['left_index']}.",
        ("result.insert(0, left_squared)", 2): lambda ctx: (
            f"Tie: prepend {ctx.before['left_squared']} for the left end..."
        ),
        ("result.insert(0, right_squared)", 2): lambda ctx: (
            f"...and {ctx.before['right_squared']} for the right end. Both values are placed at once."
        ),
        ("right_index -= 1", 2): lambda ctx: f"R moves left to {ctx.after['right_index']}.",
        ("left_index += 1", 2): lambda ctx: (
            f"L moves right to {ctx.after['left_index']}. A tie moves both pointers, so they can "
            "cross (L > R) without ever being equal."
        ),
        "if len(result) == len(nums) - 1": note_leftover,
        "result.insert(0, nums[left_index] ** 2)": lambda ctx: (
            f"Place the last value's square, {ctx.before['nums'][ctx.before['left_index']] ** 2}, at the front."
        ),
        "return result": lambda ctx: "Every square was prepended in decreasing order, so result is sorted.",
    },
    invariants=(
        Invariant(
            "result is exactly the sorted squares of every value outside nums[L..R]",
            prefix_is_placed,
        ),
        Invariant("Every placed square is at least every unplaced square", placed_dominate),
        Invariant("The largest unplaced square is at an end: nums[L]² or nums[R]²", max_at_an_end),
    ),
    checkpoints=("while left_index < right_index",),
)

CASES = (
    Case(
        "mixed",
        "Mixed signs",
        "normal",
        {"nums": [-4, -1, 0, 3, 10]},
        "The canonical example. The pointers alternate as the larger magnitude switches sides.",
    ),
    Case(
        "mixed_right_heavy",
        "Duplicate squares",
        "normal",
        {"nums": [-7, -3, 2, 3, 11]},
        "Both 3 and -3 square to 9; the pointers meet in the middle of the positive run.",
    ),
    Case(
        "all_negative",
        "All negative",
        "boundary",
        {"nums": [-5, -3, -2, -1]},
        "Magnitudes decrease left to right, so every square comes from L and R never moves.",
    ),
    Case(
        "all_non_negative",
        "All non-negative",
        "boundary",
        {"nums": [0, 1, 2, 5]},
        "Every square comes from R. In the for variant L moves only once, on the final L == R iteration.",
    ),
    Case(
        "end_ties",
        "Ties at the ends",
        "edge",
        {"nums": [-3, -3, 2, 3]},
        "Equal magnitudes at L and R: the for variant's else branch takes the left copy, the while "
        "variant's dedicated tie branch takes both.",
    ),
    Case(
        "center_tie",
        "Tie consumes all",
        "edge",
        {"nums": [-2, 2]},
        "The while variant's tie moves both pointers so L > R; the leftover check must not fire.",
    ),
    Case(
        "odd_leftover",
        "Odd leftover",
        "edge",
        {"nums": [-2, -1, 2]},
        "The while loop stops with L == R and the post-loop check places the middle value.",
    ),
    Case(
        "single",
        "Single element",
        "boundary",
        {"nums": [-6]},
        "One element: the for loop runs once with L == R; the while loop never runs at all.",
    ),
    Case(
        "zeros",
        "All zeros",
        "edge",
        {"nums": [0, 0, 0]},
        "Every comparison is a tie of magnitude 0.",
    ),
    Case(
        "empty",
        "Empty",
        "boundary",
        {"nums": []},
        "Outside LeetCode's constraints (n >= 1), but both variants return [] after zero iterations.",
    ),
)


def random_args(rng: random.Random) -> Dict[str, Any]:
    """
    Generates a random sorted input, biased toward duplicates and mirrored magnitudes.

    Parameters
    ----------
    rng : random.Random
        The seeded generator.

    Returns
    -------
    Dict[str, Any]
        Keyword arguments with a sorted `nums` of length 0 to 12.
    """
    span = rng.choice([3, 6, 50])
    return {"nums": sorted(rng.randint(-span, span) for _ in range(rng.randint(0, 12)))}


SPEC = ProblemSpec(
    key="sorted_squares",
    title="Squares of a Sorted Array",
    pattern="Two pointers, opposite ends",
    statement=(
        "Given an integer array nums sorted in non-decreasing order, return an array of the "
        "squares of each number, also sorted in non-decreasing order."
    ),
    solution="../python3/sorted_squares.py",
    variants=(FILL_FROM_BACK, PREPEND),
    cases=CASES,
    reference=lambda args: sorted(value * value for value in args["nums"]),
    parse_input=lambda text: {
        "nums": parse_int_list(text, "nums", max_len=16, non_decreasing=True)
    },
    input_example="[-5, -2, 0, 1, 3, 4]",
    input_hint="A sorted list of up to 16 integers, for example [-5, -2, 0, 1, 3, 4]",
    cpp=CppSource("../c++/sorted_squares/sorted_squares.cpp", "std::vector<int> sortedSquares("),
    random_args=random_args,
    cpp_check=CppCheck(
        harness="sorted_squares_harness.cpp",
        encode=lambda args: " ".join(str(value) for value in args["nums"]),
        decode=lambda line: [int(token) for token in line.split()],
    ),
)

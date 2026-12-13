# Squares of a Sorted Array

[▶ Visualization](https://yangwu1227.github.io/leetcode-ds-algo/array_and_strings/two_pointers/viz/sorted_squares.html) ([local](viz/sorted_squares.html)) · [Python](python3/sorted_squares.py) · [C++](c++/sorted_squares/sorted_squares.cpp) · LeetCode 977

Given `nums` sorted in non-decreasing order, return the squares of each number, also sorted. `[-4, -1, 0, 3, 10]` → `[0, 1, 9, 16, 100]`.

## Recognize it

- The input is sorted, but the transform (square, `abs`, any convex function) breaks the order.
- The transformed values form a valley, so the largest one is always at an end.
- The output must be sorted, so we can emit it in order instead of sorting: **opposite-end two pointers, fill the output from the back.**

## Key insight

```
nums     -4  -1   0   3  10
squares  16   1   0   9 100     decreasing, then increasing
```

The squares are two sorted runs, so sorting them is a merge, $O(n)$ instead of $O(n \log n)$. Merging from the outside in avoids finding where the runs meet: compare the two ends, and the larger magnitude gives the largest remaining square.

## Algorithm (`sorted_squares_for`)

1. `L = 0`, `R = n - 1`, `result = [0] * n`.
2. For `i` from `n - 1` down to `0`:
3. if `|nums[L]| < |nums[R]|`, write `nums[R]²` to `result[i]` and move `R` left;
4. otherwise (including ties), write `nums[L]²` and move `L` right. The equal right value is placed next iteration.

The loop is driven by the output slot `i`, so it runs exactly `n` times and needs no tie branch or post-loop fix-up. The `sorted_squares_while` variant is driven by the pointers instead and needs both; the visualization's "Tie consumes all" and "Odd leftover" presets show why.

## Trace

Generated from the recorded run of `nums = [-4, -1, 0, 3, 10]`:

| i | L, R | compare | take | result |
|---|---|---|---|---|
| 4 | 0, 4 | `4 < 10` True | 10² | `[0, 0, 0, 0, 100]` |
| 3 | 0, 3 | `4 < 3` False | (-4)² | `[0, 0, 0, 16, 100]` |
| 2 | 1, 3 | `1 < 3` True | 3² | `[0, 0, 9, 16, 100]` |
| 1 | 1, 2 | `1 < 0` False | (-1)² | `[0, 1, 9, 16, 100]` |
| 0 | 2, 2 | `0 < 0` False | 0² | `[0, 1, 9, 16, 100]` |

## Why it works

**Lemma.** For `L <= k <= R`, sortedness gives `nums[L] <= nums[k] <= nums[R]`. If `nums[k] >= 0` then `|nums[k]| <= |nums[R]|`; otherwise `|nums[k]| <= |nums[L]|`. So the largest square in the window sits at an end.

**Invariant.** At the loop head, `result[i+1:]` holds the squares of every value outside `nums[L..R]`, sorted, and each is at least every square still inside. The lemma keeps this true each iteration; after `n` iterations the window is empty and `result` is complete. The visualization checks this invariant live at every loop head.

## Complexity

| Variant | Time | Auxiliary space |
|---|---|---|
| Fill from back (`for`, and the C++ solution) | $O(n)$: `n` iterations of $O(1)$ work | $O(1)$, plus the $O(n)$ output |
| Prepend (`while`) | $O(n^2)$: each `insert(0, x)` shifts all $k$ elements, $\sum k = n(n-1)/2$ | $O(1)$, plus the $O(n)$ output |

## Python vs. C++

- **C++ takes `const std::vector<int>&`** to avoid copying the input; it used to take the vector by value.
- **Squaring uses integer multiplication.** `std::pow` returned a `double` that was narrowed back to `int`. Python ints never overflow; in C++ the square of $\|x\| \le 10^4$ fits in a 32-bit `int`.
- **Memory:** a Python list stores 8-byte pointers to boxed int objects; a `std::vector<int>` stores 4-byte ints contiguously.

## Related

- LeetCode 360, Sort Transformed Array: any quadratic. When $a > 0$, fill from the back; when $a < 0$, fill from the front.
- LeetCode 88, Merge Sorted Array: the same fill-from-the-back idiom.
- The merge step of merge sort, and the "discard one end" argument of Two Sum II.

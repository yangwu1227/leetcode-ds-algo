# Algorithm Visualizer

Interactive, step-by-step visualizations generated from the **actual execution** of the solutions in this repository. Every pointer position, condition value, and array state on screen was recorded from the unmodified solution file; nothing is re-implemented for display.

Example: [Squares of a Sorted Array](../array_and_strings/two_pointers/viz/sorted_squares.html) ([walkthrough](../array_and_strings/two_pointers/sorted_squares.md)).

## How it works

```
python3/foo.py (unmodified)          viz/foo_spec.py (declarative)
          │                                   │
          ▼                                   ▼
  visualizer/tracer  ── sys.settrace ──▶ steps ──▶ annotate (notes, pointers, regions, invariants)
          │                                                      │
          │   verify: reference oracle, untraced call,           ▼
          │   branch consistency, invariants             viz/foo.bundle.js (generated)
          │                                                      │
          └─▶ Pyodide in the browser (custom input) ─────────────┤
                                                                 ▼
                                   visualizer/web/player.js renders viz/foo.html
```

1. **Recording** (`tracer/recorder.py`). The target function runs under `sys.settrace`. At every line event the tracer deep copies the frame's locals. Only the target function's frame is traced, so `len`, `abs`, and similar calls produce no noise.
2. **Steps** (`tracer/steps.py`). Consecutive snapshots become steps of the form "line X just ran; here is the state before and after". A static analysis of the source (`tracer/source.py`) adds, generically and for every problem:
   - **condition evaluation** with values substituted, for example `left_abs < right_abs → 4 < 10 → True`, respecting short-circuiting;
   - **the branch actually taken**, compared against the evaluated condition (a mismatch would mean a tracer bug);
   - **cells read and written** by the line, resolving indices such as `nums[right_index]` against the recorded state;
   - **structural edits** such as `insert(0, x)`, reported as "inserted at 0, k shifted" and verified by replaying them.
3. **Annotation** (`viz/*_spec.py`). A small declarative spec says which arrays to draw, which integer variables are pointers into them, how to shade regions, what to say about each line (keyed by source text, not line numbers), which invariants to check, and how Python lines map to C++ lines.
4. **Verification** (`tracer/bundle.py`). Every trace records four checks: the output equals an independent reference oracle; the output equals an untraced call (tracing did not change behavior); every condition agrees with the branch taken; every invariant held at every checkpoint. The page shows these as badges.
5. **Playback** (`web/`). One shared, dependency-free player renders every problem: synchronized Python and C++ code, pointer markers with their previous positions, read and write highlights, a variables table with previous values, condition and explanation cards, invariants, per-line execution counts, play, pause, step, scrub, speed control, keyboard shortcuts, deep links (`#v=variant&c=case&s=step`), and light and dark themes.
6. **Custom input.** The bundle embeds the tracer, the spec, and the solution source. Clicking **Trace** loads Pyodide 0.26.4 (Python 3.12, about 10 MB, first time only) from jsDelivr and runs the same tracer on the same source. The test suite confirms the browser produces a trace identical to local CPython 3.12.

## Commands

Run from the repository root. Only the standard library is required.

```bash
# Rebuild every page (viz/<key>.bundle.js and viz/<key>.html next to each spec)
python3.12 -m visualizer.build

# Fail if any generated file is stale
python3.12 -m visualizer.build --check

# Run the test suite: tracer unit tests, every spec's presets plus fuzzing, the C++ differential test, and a headless browser test
python3.12 -m unittest discover -s visualizer/tests -t .
```

The build uses Python 3.12 so preset traces match Pyodide's Python 3.12. For the current problems, 3.12, 3.13, and 3.15 produce identical step sequences, but line events can differ across versions for some constructs, so the build warns on any other version.

The C++ differential test uses `$CXX` if set, otherwise `c++`, `g++`, or `clang++`. The browser test uses `$CHROME` if set, otherwise a standard Chrome or Chromium install. Each test skips cleanly when its tool is missing.

To view a page, open `viz/<key>.html` in a browser straight from disk; no server is needed.

## Adding a problem

1. Create `viz/<key>_spec.py` next to the problem's `python3/` folder. Copy `array_and_strings/two_pointers/viz/sorted_squares_spec.py` as a template and define `SPEC = ProblemSpec(...)` with:
   - `variants`: the function to trace (`qualname`), how to call it, the `ArrayView`s to draw, `notes` keyed by a unique substring of the source line (use `("text", 2)` for the second occurrence), `invariants`, `checkpoints`, and optionally `cpp_lines`;
   - `cases`: normal, boundary, and tricky inputs, each with a sentence on which path it exercises;
   - `reference`: an obviously correct oracle, usually brute force;
   - `parse_input`, `input_example`, `input_hint` for custom input;
   - optionally `random_args` for fuzzing and `cpp_check` with a stdin harness for the C++ differential test.
2. Run `python3.12 -m visualizer.build` and the test suite.
3. Link the page from the problem's walkthrough.

Anchors are resolved at build time, so a spec that falls out of sync with an edited solution fails loudly instead of highlighting the wrong line.

## Design decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Trace the real solution with `sys.settrace` | Re-implement each algorithm in JavaScript; hand-author frames | The visualization cannot drift from the code, and conditions and branches are observed, not asserted. |
| Declarative spec per problem, generic tracer and player | A bespoke animation per problem | New problems cost one spec file, typically 200 to 400 lines, mostly explanations. |
| Vanilla JavaScript with classic scripts, no build step | React or D3 with a bundler | No toolchain to maintain, and the pages work from `file://`. ES modules would not. |
| Precomputed bundles plus Pyodide on demand | A Pyodide-only page; a local server | Pages open instantly and offline for presets, and custom input still runs the real code. |
| Stdlib-only Python and `unittest` | `pytest`, `loguru` | No new dependencies, and the tracer has to run inside Pyodide. |
| C++ highlights mapped from Python lines | Instrumenting or compiling C++ to WebAssembly | The C++ solutions mirror the Python ones statement by statement. Correctness of the C++ is verified separately by the differential test against the same oracle. |

## Limitations

- C++ is not executed in the browser; its highlight is a statement mapping. Its outputs are verified by the differential test.
- Only the first activation of the target function is traced, so recursive solutions need a frame-aware extension. That is the natural next step for the trees and graphs folders.
- Values are deep copied per line, so traces are capped at `max_events` (4000 by default) and custom inputs are size-limited by each spec.
- Conditions are evaluated a second time, after the fact, on copies of the recorded state. A condition with side effects on module globals would be re-run; none of the current solutions have one.

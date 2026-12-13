"""
Execution tracer for the interactive algorithm visualizer.

The tracer runs an unmodified solution function under `sys.settrace`, snapshots its local
variables at every line event, and turns those snapshots into self-describing steps that the
web player renders. Only the standard library is used so the same code runs under CPython and
under Pyodide in the browser.
"""

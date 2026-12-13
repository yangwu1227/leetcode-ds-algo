// Lazily loads Pyodide and runs the same Python tracer the build uses, for custom inputs
(function () {
  "use strict";

  const PYODIDE_VERSION = "0.26.4";
  const PYODIDE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
  const ROOT = "/repo";
  let ready = null;

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.onload = resolve;
      script.onerror = () => reject(new Error("Could not download the Python runtime; custom input needs a network connection"));
      document.head.append(script);
    });
  }

  // Writes the tracer, spec, and solution sources into Pyodide's virtual file system once
  async function boot(bundle, onStatus) {
    onStatus("Downloading the Python runtime (about 10 MB, first run only)...");
    await loadScript(PYODIDE_URL + "pyodide.js");
    onStatus("Starting Python...");
    const pyodide = await window.loadPyodide({ indexURL: PYODIDE_URL });
    for (const [path, content] of Object.entries(bundle.runtime.files)) {
      const full = `${ROOT}/${path}`;
      pyodide.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
      pyodide.FS.writeFile(full, content);
    }
    pyodide.runPython(`import sys\nsys.path.insert(0, ${JSON.stringify(ROOT)})`);
    return pyodide;
  }

  async function trace(bundle, text, onStatus) {
    if (!ready) {
      ready = boot(bundle, onStatus).catch((error) => {
        ready = null;
        throw error;
      });
    }
    const pyodide = await ready;
    onStatus("Tracing...");
    pyodide.globals.set("algoviz_spec", bundle.runtime.spec);
    pyodide.globals.set("algoviz_text", text);
    const output = pyodide.runPython(
      "from visualizer.tracer.bundle import trace_custom\ntrace_custom(algoviz_spec, algoviz_text)",
    );
    return JSON.parse(output);
  }

  window.AlgoViz = Object.assign(window.AlgoViz || {}, {
    runtime: { trace, pyodideVersion: PYODIDE_VERSION },
  });
})();

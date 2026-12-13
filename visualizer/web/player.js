// Playback controller: owns the selected variant, case, and step, and re-renders on change
(function () {
  "use strict";

  const { h, codeListing, pointerColors, arrayWidget, variablesTable, conditionCard, invariantsCard, pyRepr } =
    window.AlgoViz.render;

  // Milliseconds per step; the default is deliberately slow enough to read each explanation
  const SPEEDS = [6000, 4000, 2500, 1600, 1000, 600, 300];
  const DEFAULT_SPEED = 2;
  const KIND_ORDER = ["normal", "boundary", "edge", "custom"];
  const KIND_LABEL = { normal: "Normal", boundary: "Boundary", edge: "Tricky", custom: "Custom" };

  const ICONS = {
    restart: "M6 6h2v12H6zm3.5 6 8.5 6V6z",
    back: "M15.4 7.4 14 6l-6 6 6 6 1.4-1.4L10.8 12z",
    play: "M8 5v14l11-7z",
    pause: "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
    forward: "M8.6 16.6 10 18l6-6-6-6-1.4 1.4 4.6 4.6z",
    end: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  };

  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", ICONS[name]);
    svg.append(path);
    return svg;
  }

  function readHash() {
    const params = new URLSearchParams(location.hash.slice(1));
    return { variant: params.get("v"), caseKey: params.get("c"), step: Number(params.get("s") || 0) };
  }

  function mount(root, bundle) {
    if (!bundle || bundle.schema !== 1) {
      root.textContent = "The trace bundle is missing or has an unsupported schema; rebuild with python3.12 -m visualizer.build";
      return null;
    }
    const fromHash = readHash();
    const state = {
      variant: bundle.variants.some((v) => v.key === fromHash.variant) ? fromHash.variant : bundle.variants[0].key,
      caseKey: bundle.cases.some((c) => c.key === fromHash.caseKey) ? fromHash.caseKey : bundle.cases[0].key,
      index: 0,
      playing: false,
      speed: DEFAULT_SPEED,
      lang: "python",
      custom: null,
      timer: null,
    };

    const variantMeta = () => bundle.variants.find((v) => v.key === state.variant);
    const caseMeta = () =>
      state.caseKey === "custom"
        ? { key: "custom", label: "Custom", kind: "custom", description: "Your input, traced in the browser by the same Python tracer.", args: state.custom.args }
        : bundle.cases.find((c) => c.key === state.caseKey);
    const trace = () => (state.caseKey === "custom" ? state.custom.traces[state.variant] : variantMeta().traces[state.caseKey]);
    const steps = () => trace().steps;

    // Static layout
    const variantButtons = bundle.variants.map((v) =>
      h("button", { type: "button", "data-variant": v.key, onclick: () => selectVariant(v.key) }, v.label),
    );
    const variantSummary = h("p", { class: "variant-summary" });
    const caseGroups = h("div", { class: "case-groups" });
    const caseDetail = h("p", { class: "case-detail" });
    const customInput = h("input", {
      id: "custom-input",
      type: "text",
      value: bundle.input.example,
      spellcheck: "false",
      autocomplete: "off",
      "aria-describedby": "custom-status",
    });
    const customButton = h("button", { type: "submit", class: "btn primary" }, "Trace");
    const customStatus = h("div", { id: "custom-status", class: "custom-status" }, bundle.input.hint);
    const customForm = h(
      "form",
      { class: "custom", onsubmit: (event) => { event.preventDefault(); runCustom(); } },
      h("label", { for: "custom-input" }, "Custom input"),
      customInput,
      customButton,
      customStatus,
    );

    const langButtons = ["python", "cpp"].map((lang) =>
      h("button", { type: "button", "data-lang": lang, onclick: () => selectLang(lang), disabled: lang === "cpp" && !bundle.cpp }, lang === "python" ? "Python" : "C++"),
    );
    const codePath = h("span", { class: "code-path" });
    const codeHolder = h("div", {});
    const codeNote = h("div", { class: "code-note" });
    const codePane = h(
      "section",
      { class: "pane code-pane", "aria-label": "Source code" },
      h("div", { class: "pane-head" }, h("div", { class: "segmented" }, langButtons), codePath),
      codeHolder,
      codeNote,
    );
    const statePane = h("section", { class: "pane state-pane", "aria-live": "polite", "aria-label": "Execution state" });

    const buttons = {
      restart: h("button", { type: "button", title: "Restart (Home)", "aria-label": "Restart", onclick: () => go(0) }, icon("restart")),
      back: h("button", { type: "button", title: "Step back (Left arrow)", "aria-label": "Step back", onclick: () => go(state.index - 1) }, icon("back")),
      play: h("button", { type: "button", class: "play", title: "Play or pause (Space)", "aria-label": "Play", onclick: togglePlay }, icon("play")),
      forward: h("button", { type: "button", title: "Step forward (Right arrow)", "aria-label": "Step forward", onclick: () => go(state.index + 1) }, icon("forward")),
      end: h("button", { type: "button", title: "Jump to end (End)", "aria-label": "Jump to end", onclick: () => go(steps().length - 1) }, icon("end")),
    };
    const scrubber = h("input", { type: "range", min: 0, value: 0, "aria-label": "Step", oninput: (event) => go(Number(event.target.value)) });
    const stepCount = h("span", { class: "step-count" });
    const speedInput = h("input", { type: "range", min: 0, max: SPEEDS.length - 1, value: state.speed, "aria-label": "Playback speed", oninput: (event) => setSpeed(Number(event.target.value)) });
    const speedOut = h("output", {});
    const controls = h(
      "footer",
      { class: "controls" },
      h(
        "div",
        { class: "controls-inner" },
        h("div", { class: "transport" }, Object.values(buttons)),
        h("div", { class: "timeline" }, scrubber, stepCount),
        h("label", { class: "speed" }, "Speed", speedInput, speedOut),
        h("span", { class: "keys" }, h("kbd", {}, "Space"), " play ", h("kbd", {}, "←"), h("kbd", {}, "→"), " step ", h("kbd", {}, "["), h("kbd", {}, "]"), " speed"),
      ),
    );

    root.replaceChildren(
      h(
        "header",
        { class: "top" },
        h("div", { class: "title-row" }, h("h1", {}, bundle.problem.title), h("span", { class: "chip" }, bundle.problem.pattern)),
        h("p", { class: "statement" }, bundle.problem.statement),
        h("div", { class: "toolbar" }, h("div", { class: "segmented", role: "group", "aria-label": "Implementation" }, variantButtons)),
        variantSummary,
      ),
      h("section", { class: "cases", "aria-label": "Inputs" }, caseGroups, caseDetail, customForm),
      h("main", { class: "stage" }, codePane, statePane),
      h(
        "p",
        { class: "footnote" },
        "Every value shown was recorded by ",
        h("code", {}, "visualizer/tracer"),
        ` running the unmodified ${bundle.python.path} under sys.settrace (Python ${bundle.runtime.python}). `,
        "C++ highlights are mapped statement by statement from the Python line; C++ is not executed here.",
      ),
      controls,
    );

    let listing = null;

    function buildCode() {
      const meta = variantMeta();
      if (state.lang === "cpp" && bundle.cpp && meta.hasCpp) {
        listing = codeListing(bundle.cpp.lines, bundle.cpp.first, bundle.cpp.last, "cpp");
        codePath.textContent = bundle.cpp.path;
        codeNote.textContent = "The highlighted C++ statement is the counterpart of the Python line that just executed.";
      } else if (state.lang === "cpp") {
        listing = null;
        codePath.textContent = bundle.cpp ? bundle.cpp.path : "";
        codeNote.textContent = "";
        codeHolder.replaceChildren(
          h("div", { class: "code-note" }, `This variant has no C++ counterpart; the C++ solution implements "${bundle.variants.find((v) => v.hasCpp)?.label || "another variant"}".`),
        );
        return;
      } else {
        listing = codeListing(bundle.python.lines, meta.first, meta.last, "python");
        codePath.textContent = bundle.python.path;
        codeNote.textContent = "Highlighted: the line that just executed. Dashed: the line that runs next. Left column: how many times each line has run.";
      }
      codeHolder.replaceChildren(listing.element);
    }

    function buildCases() {
      const all = bundle.cases.slice();
      if (state.custom) all.push({ key: "custom", label: "Custom", kind: "custom" });
      caseGroups.replaceChildren(
        ...KIND_ORDER.filter((kind) => all.some((c) => c.kind === kind)).map((kind) =>
          h(
            "div",
            { class: "case-group" },
            h("span", { class: "case-kind" }, KIND_LABEL[kind]),
            all
              .filter((c) => c.kind === kind)
              .map((c) => h("button", { type: "button", class: "case-chip", "data-case": c.key, "aria-pressed": String(c.key === state.caseKey), onclick: () => selectCase(c.key) }, c.label)),
          ),
        ),
      );
    }

    function renderHeader() {
      for (const button of variantButtons) button.setAttribute("aria-pressed", String(button.dataset.variant === state.variant));
      for (const button of langButtons) button.setAttribute("aria-pressed", String(button.dataset.lang === state.lang));
      variantSummary.textContent = variantMeta().summary;
      const current = caseMeta();
      const args = Object.entries(current.args).map(([name, value]) => h("code", {}, `${name} = ${pyRepr(value)}`));
      const t = trace();
      caseDetail.replaceChildren(
        ...args,
        " → ",
        h("code", {}, pyRepr(t.expected)),
        " · ",
        current.description,
      );
      for (const chip of caseGroups.querySelectorAll(".case-chip")) chip.setAttribute("aria-pressed", String(chip.dataset.case === state.caseKey));
    }

    function renderCode(step, all) {
      if (!listing) return;
      const counts = new Map();
      for (let k = 1; k <= state.index; k += 1) {
        const line = state.lang === "cpp" ? all[k].cpp : all[k].line;
        // Two Python statements can map to one C++ statement, such as both pointer initializations
        if (state.lang === "cpp" && line === all[k - 1].cpp) continue;
        if (line) counts.set(line, (counts.get(line) || 0) + 1);
      }
      const executed = state.lang === "cpp" ? step.cpp : step.line;
      const nextStep = all[state.index + 1];
      const next = state.lang === "cpp" ? nextStep && nextStep.cpp : step.next;
      for (const [number, { row, count }] of listing.rows) {
        row.classList.toggle("executed", state.index > 0 && number === executed);
        row.classList.toggle("next", number === next && number !== executed);
        count.textContent = counts.get(number) ? "×" + counts.get(number) : "";
      }
      const target = listing.rows.get(executed) || listing.rows.get(next);
      if (target) {
        const box = listing.element;
        const top = target.row.offsetTop - box.offsetTop;
        if (top < box.scrollTop || top > box.scrollTop + box.clientHeight - 40) box.scrollTop = Math.max(0, top - box.clientHeight / 3);
      }
    }

    function loopCard(step, text) {
      if (step.flow !== "iterate" && step.flow !== "exhausted") return null;
      return h(
        "div",
        { class: "card condition" },
        h("h3", {}, "Loop"),
        h("div", { class: "flow" }, step.flow === "iterate" ? `${text.trim().replace(/:$/, "")} produced the next value` : "The iterator is exhausted, so the loop ends"),
      );
    }

    function renderState(step, all) {
      const meta = variantMeta();
      const t = trace();
      const colors = pointerColors(meta);
      const previous = state.index > 0 ? all[state.index - 1] : null;
      const lineText = bundle.python.lines[step.line - 1] || "";
      const kind = /^\s*while\b/.test(lineText) ? "while" : "if";
      const checkpointStep = all.find((s) => s.inv);
      const checkpointLabel = checkpointStep ? `"${bundle.python.lines[checkpointStep.line - 1].trim()}"` : "the loop header";

      const checks = t.checks;
      const badges = h(
        "div",
        { class: "badges" },
        h("span", { class: "badge" + (checks.matchesReference ? "" : " bad"), title: "The traced output equals an independent brute-force oracle" }, checks.matchesReference ? "Output matches reference" : "Output differs from reference"),
        h("span", { class: "badge" + (checks.flowConsistent ? "" : " bad"), title: "Every evaluated condition agrees with the branch Python actually took" }, checks.flowConsistent ? "Branches consistent" : "Branch mismatch"),
        h("span", { class: "badge" + (checks.invariantsHold ? "" : " bad"), title: "Every invariant held at every checkpoint" }, checks.invariantsHold ? "Invariants hold" : "Invariant violated"),
      );
      const banner = h(
        "div",
        { class: "banner" },
        h("strong", {}, state.index === 0 ? "Call" : `Executed line ${step.line}`),
        step.next ? h("span", {}, `next: line ${step.next}`) : h("span", {}, step.ret ? "function returned" : ""),
        badges,
      );

      let noteText = step.note;
      if (state.index === 0) {
        noteText = "The function is called. Arguments: " + Object.entries(step.vars).map(([name, value]) => `${name} = ${pyRepr(value)}`).join(", ") + ".";
      }
      const note = h(
        "div",
        { class: "card" },
        h("h3", {}, "Why"),
        step.error ? h("div", { class: "error-note" }, step.error) : null,
        h("div", { class: "note" + (noteText ? "" : " empty") }, noteText || lineText.trim()),
      );

      const arrayNames = new Set(meta.arrays.map((array) => array.name));
      const arrays = h(
        "div",
        { class: "card" },
        h("h3", {}, "Data"),
        h("div", { class: "legend" }, h("span", { class: "lg-read" }, "read by this line"), h("span", { class: "lg-write" }, "written by this line")),
        ...meta.arrays.map((array) => arrayWidget(array, step, colors)),
      );
      const vars = variablesTable(step, previous, arrayNames, colors);
      const parts = [
        banner,
        conditionCard(step, kind) || loopCard(step, lineText),
        note,
        arrays,
        vars ? h("div", { class: "card" }, h("h3", {}, "Variables"), vars) : null,
        invariantsCard(meta, all, state.index, checkpointLabel),
      ];
      if (step.ret) {
        parts.push(
          h(
            "div",
            { class: "card result-card" },
            h("h3", {}, "Returned"),
            h("div", { class: "out" }, pyRepr(step.value)),
            h("div", { class: "inv-when" }, checks.matchesReference ? `Equals the reference answer ${pyRepr(t.expected)}` : `Reference answer is ${pyRepr(t.expected)}`),
          ),
        );
      }
      if (t.truncated) parts.unshift(h("div", { class: "error-note" }, "The trace hit its event limit and was cut short."));
      statePane.replaceChildren(...parts.filter(Boolean));
    }

    function renderControls(total) {
      scrubber.max = String(total - 1);
      scrubber.value = String(state.index);
      stepCount.textContent = `${state.index} / ${total - 1}`;
      buttons.back.disabled = state.index === 0;
      buttons.restart.disabled = state.index === 0;
      buttons.forward.disabled = state.index >= total - 1;
      buttons.end.disabled = state.index >= total - 1;
      buttons.play.replaceChildren(icon(state.playing ? "pause" : "play"));
      buttons.play.setAttribute("aria-label", state.playing ? "Pause" : "Play");
      speedOut.textContent = (SPEEDS[state.speed] / 1000).toFixed(1) + " s/step";
    }

    function render() {
      const all = steps();
      state.index = Math.max(0, Math.min(state.index, all.length - 1));
      const step = all[state.index];
      renderHeader();
      renderCode(step, all);
      renderState(step, all);
      renderControls(all.length);
      if (state.caseKey !== "custom") {
        history.replaceState(null, "", `#v=${state.variant}&c=${state.caseKey}&s=${state.index}`);
      }
    }

    function go(index) {
      state.index = index;
      if (state.index >= steps().length - 1) stop();
      render();
    }

    function stop() {
      state.playing = false;
      clearTimeout(state.timer);
    }

    function schedule() {
      clearTimeout(state.timer);
      state.timer = setTimeout(() => {
        if (!state.playing) return;
        go(state.index + 1);
        if (state.playing) schedule();
      }, SPEEDS[state.speed]);
    }

    function togglePlay() {
      if (state.playing) {
        stop();
      } else {
        if (state.index >= steps().length - 1) state.index = 0;
        state.playing = true;
        schedule();
      }
      render();
    }

    function setSpeed(index) {
      state.speed = Math.max(0, Math.min(SPEEDS.length - 1, index));
      speedInput.value = String(state.speed);
      if (state.playing) schedule();
      renderControls(steps().length);
    }

    function selectVariant(key) {
      stop();
      state.variant = key;
      state.index = 0;
      buildCode();
      render();
    }

    function selectCase(key) {
      stop();
      state.caseKey = key;
      state.index = 0;
      render();
    }

    function selectLang(lang) {
      state.lang = lang;
      buildCode();
      render();
    }

    async function runCustom() {
      stop();
      customButton.disabled = true;
      customStatus.classList.remove("error");
      const status = (text) => { customStatus.textContent = text; };
      try {
        const result = await window.AlgoViz.runtime.trace(bundle, customInput.value, status);
        if (result.error) {
          customStatus.classList.add("error");
          status(result.error);
          return;
        }
        state.custom = result;
        buildCases();
        selectCase("custom");
        status(`Traced ${customInput.value.trim()} with Python in the browser.`);
      } catch (error) {
        customStatus.classList.add("error");
        status(String(error.message || error));
      } finally {
        customButton.disabled = false;
      }
    }

    document.addEventListener("keydown", (event) => {
      // Focused form controls handle their own keys; acting here too would step twice
      const target = event.target;
      if (target instanceof HTMLInputElement || target instanceof HTMLSelectElement) return;
      if (target instanceof HTMLButtonElement && (event.key === " " || event.key === "Enter")) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const actions = {
        " ": togglePlay,
        ArrowRight: () => go(state.index + 1),
        ArrowLeft: () => go(state.index - 1),
        Home: () => go(0),
        End: () => go(steps().length - 1),
        "[": () => setSpeed(state.speed - 1),
        "]": () => setSpeed(state.speed + 1),
      };
      const action = actions[event.key];
      if (!action) return;
      event.preventDefault();
      if (event.key !== " " && event.key !== "[" && event.key !== "]") stop();
      action();
    });

    buildCode();
    buildCases();
    state.index = fromHash.step || 0;
    render();

    // Exposed for automated tests and for debugging in the console
    return { state, go, selectVariant, selectCase, selectLang, render, steps, trace };
  }

  window.AlgoViz = Object.assign(window.AlgoViz || {}, { mount });
})();

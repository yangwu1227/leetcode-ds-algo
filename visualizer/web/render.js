// Rendering widgets shared by every visualization page; pure functions from trace data to DOM
(function () {
  "use strict";

  const PY_KEYWORDS = new Set([
    "def", "return", "if", "elif", "else", "while", "for", "in", "and", "or", "not", "is",
    "None", "True", "False", "class", "break", "continue", "pass", "lambda", "import", "from",
    "with", "as", "try", "except", "finally", "raise", "yield", "global", "nonlocal", "del",
  ]);
  const CPP_KEYWORDS = new Set([
    "int", "bool", "char", "void", "auto", "const", "return", "if", "else", "while", "for",
    "true", "false", "std", "vector", "string", "size_t", "long", "double", "break", "continue",
    "static", "struct", "class", "nullptr", "unsigned",
  ]);
  const POINTER_COLORS = ["var(--ptr-1)", "var(--ptr-2)", "var(--ptr-3)", "var(--ptr-4)"];

  // Builds an element; attributes starting with "on" become listeners, null children are skipped
  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "class") node.className = value;
      else if (key === "style") node.style.cssText = value;
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  // Formats a JSON value the way Python's repr would show it
  function pyRepr(value, type) {
    if (type === "tuple") return "(" + value.map((item) => pyRepr(item)).join(", ") + (value.length === 1 ? ",)" : ")");
    if (type === "deque") return "deque(" + pyRepr(value) + ")";
    if (type === "set" || type === "frozenset") return value.length ? "{" + value.map((item) => pyRepr(item)).join(", ") + "}" : "set()";
    if (value === null) return "None";
    if (value === true) return "True";
    if (value === false) return "False";
    if (typeof value === "string") return "'" + value.replace(/\\/g, "\\\\").replace(/'/g, "\\'") + "'";
    if (Array.isArray(value)) return "[" + value.map((item) => pyRepr(item)).join(", ") + "]";
    if (typeof value === "object") {
      return "{" + Object.entries(value).map(([key, item]) => pyRepr(key) + ": " + pyRepr(item)).join(", ") + "}";
    }
    return String(value);
  }

  // Splits a source line into highlighted tokens; strings are kept intact so keywords inside them stay plain
  function highlight(text, lang) {
    const keywords = lang === "cpp" ? CPP_KEYWORDS : PY_KEYWORDS;
    const commentStart = findComment(text, lang);
    const code = commentStart < 0 ? text : text.slice(0, commentStart);
    const parts = [];
    const tokens = code.match(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[A-Za-z_]\w*|\s+|./g) || [];
    for (const token of tokens) {
      parts.push(keywords.has(token) ? h("span", { class: "kw" }, token) : token);
    }
    if (commentStart >= 0) parts.push(h("span", { class: "comment" }, text.slice(commentStart)));
    return parts;
  }

  // Finds where a comment starts, ignoring comment markers inside string literals
  function findComment(text, lang) {
    let quote = null;
    for (let index = 0; index < text.length; index += 1) {
      const char = text[index];
      if (quote) {
        if (char === "\\") index += 1;
        else if (char === quote) quote = null;
        continue;
      }
      if (char === '"' || char === "'") quote = char;
      else if (lang === "python" && char === "#") return index;
      else if (lang === "cpp" && char === "/" && text[index + 1] === "/") return index;
    }
    return -1;
  }

  // Renders a code listing once; the player toggles line classes as steps change
  function codeListing(lines, first, last, lang) {
    const rows = new Map();
    const pre = h("div", { class: "code", role: "list", "aria-label": lang === "cpp" ? "C++ source" : "Python source" });
    for (let number = first; number <= last; number += 1) {
      const count = h("span", { class: "count", title: "Times this line has executed so far" });
      const row = h(
        "div",
        { class: "code-line", role: "listitem", "data-line": number },
        count,
        h("span", { class: "num" }, number),
        h("span", { class: "src" }, highlight(lines[number - 1] || "", lang)),
      );
      rows.set(number, { row, count });
      pre.append(row);
    }
    return { element: pre, rows };
  }

  // Assigns each pointer variable a stable color across every array of a variant
  function pointerColors(variantMeta) {
    const colors = {};
    let next = 0;
    for (const array of variantMeta.arrays) {
      for (const pointer of array.pointers) {
        if (!(pointer.var in colors)) {
          colors[pointer.var] = POINTER_COLORS[next % POINTER_COLORS.length];
          next += 1;
        }
      }
    }
    return colors;
  }

  function arrayWidget(meta, step, colors) {
    const values = step.vars[meta.name];
    const view = (step.arrays || {})[meta.name] || {};
    const regions = view.r || {};
    const head = h(
      "div",
      { class: "array-head" },
      h("span", { class: "array-name" }, meta.name),
      meta.caption ? h("span", { class: "array-caption" }, meta.caption) : null,
    );
    const legend = h(
      "div",
      { class: "legend" },
      Object.entries(meta.legend).map(([region, text]) => h("span", { class: "lg-" + region }, text)),
    );
    if (values === undefined) {
      return h("div", { class: "array" }, head, h("div", { class: "unassigned" }, "not assigned yet"));
    }
    const items = typeof values === "string" ? Array.from(values) : values;
    const classOf = {};
    for (const [region, indices] of Object.entries(regions)) {
      for (const index of indices) classOf[index] = region;
    }
    const reads = new Set(((step.reads || {})[meta.name]) || []);
    const written = new Set([...(((step.writes || {})[meta.name]) || []), ...(((step.cells || {})[meta.name]) || [])]);
    const edit = (step.edits || {})[meta.name];
    const shifted = new Set();
    if (edit && edit.op === "insert") for (let k = edit.at + 1; k < items.length; k += 1) shifted.add(k);
    if (edit && edit.op === "remove") for (let k = edit.at; k < items.length; k += 1) shifted.add(k);

    // Pointers may sit one past either end, such as R = -1 after the loop; phantom slots show them
    const hasPointers = meta.pointers.length > 0;
    const first = hasPointers ? -1 : 0;
    const last = hasPointers ? items.length : items.length - 1;
    const positions = view.p || {};
    const previous = view.pv || {};
    const cells = h("div", { class: "cells" });
    for (let index = first; index <= last; index += 1) {
      const phantom = index < 0 || index >= items.length;
      const slot = h("div", { class: "ptr-slot" });
      let used = false;
      for (const pointer of meta.pointers) {
        const color = colors[pointer.var];
        if (positions[pointer.var] === index) {
          used = true;
          slot.append(
            h(
              "span",
              {
                class: "ptr" + (pointer.var in previous ? " moved" : ""),
                style: `background:${color};border-top-color:${color}`,
                title: `${pointer.var} = ${index}`,
              },
              pointer.label,
            ),
          );
        } else if (previous[pointer.var] === index) {
          used = true;
          slot.append(
            h(
              "span",
              { class: "ptr ghost", style: `border-color:${color}`, title: `${pointer.var} was ${index}` },
              pointer.label,
            ),
          );
        }
      }
      const classes = ["cell"];
      if (phantom) classes.push("phantom", used ? "used" : "");
      else {
        if (classOf[index]) classes.push(classOf[index]);
        if (reads.has(index)) classes.push("read");
        if (written.has(index)) classes.push("written");
        if (shifted.has(index)) classes.push("shifted");
      }
      const label = phantom ? (used ? (index < 0 ? "before 0" : "past end") : "") : pyRepr(items[index]).replace(/^'(.*)'$/, "$1");
      cells.append(slot, h("div", { class: classes.join(" ") }, label), h("div", { class: "idx" }, phantom ? "" : index));
    }
    let editNote = null;
    if (edit) {
      editNote = edit.op === "insert"
        ? `Inserted at index ${edit.at}; ${edit.shifted} element${edit.shifted === 1 ? "" : "s"} shifted right`
        : `Removed index ${edit.at}; ${edit.shifted} element${edit.shifted === 1 ? "" : "s"} shifted left`;
    }
    return h(
      "div",
      { class: "array" },
      head,
      legend,
      items.length === 0 && !hasPointers ? h("div", { class: "unassigned" }, "[] (empty)") : h("div", { class: "cells-scroll" }, cells),
      editNote ? h("div", { class: "edit-note" }, editNote) : null,
    );
  }

  function variablesTable(step, previousStep, hidden, colors) {
    const rows = [];
    const changed = new Set(step.changed || []);
    for (const [name, value] of Object.entries(step.vars)) {
      if (hidden.has(name)) continue;
      const type = (step.types || {})[name];
      let was = null;
      if (changed.has(name) && previousStep && name in previousStep.vars) {
        was = h("span", { class: "was" }, "was " + pyRepr(previousStep.vars[name], (previousStep.types || {})[name]));
      }
      rows.push(
        h(
          "tr",
          { class: changed.has(name) ? "changed" : null },
          h("td", { class: "vname" }, colors[name] ? h("span", { class: "dot", style: `background:${colors[name]}` }) : null, name),
          h("td", { class: "vval" }, pyRepr(value, type), was),
        ),
      );
    }
    if (rows.length === 0) return null;
    return h("table", { class: "vars" }, h("tbody", {}, rows));
  }

  const FLOW_TEXT = {
    if: { enter: "True, so the if body runs", skip: "False, so the if body is skipped" },
    while: { enter: "True, so the loop body runs", exit: "False, so the loop ends" },
  };

  function conditionCard(step, kind) {
    if (!step.cond) return null;
    const value = step.cond.value;
    const valueText = value === null ? "?" : value ? "True" : "False";
    const flowText = ((FLOW_TEXT[kind] || {})[step.flow]) || "";
    return h(
      "div",
      { class: "card condition" },
      h("h3", {}, "Condition"),
      h(
        "div",
        { class: "expr" },
        h("span", {}, step.cond.src),
        h("span", { class: "arrow" }, "→"),
        h("span", {}, step.cond.subst),
        h("span", { class: "arrow" }, "→"),
        h("span", { class: "value " + (value ? "true" : "false") }, valueText),
      ),
      flowText ? h("div", { class: "flow" }, flowText) : null,
      step.flowOk === false ? h("div", { class: "error-note" }, "Tracer warning: the evaluated condition disagrees with the branch taken") : null,
    );
  }

  function invariantsCard(variantMeta, steps, index, checkpointLabel) {
    if (!variantMeta.invariants.length) return null;
    let checkedAt = -1;
    for (let k = index; k >= 0; k -= 1) {
      if (steps[k].inv) {
        checkedAt = k;
        break;
      }
    }
    const results = checkedAt >= 0 ? steps[checkedAt].inv : null;
    const when = checkedAt < 0
      ? `Not checked yet; checked each time ${checkpointLabel} runs`
      : checkedAt === index
        ? `Checked now, as ${checkpointLabel} runs`
        : `Last checked at step ${checkedAt}, when ${checkpointLabel} ran`;
    return h(
      "div",
      { class: "card" + (checkedAt !== index ? " inv-stale" : "") },
      h("h3", {}, "Loop invariants"),
      h("div", { class: "inv-when" }, when),
      h(
        "ul",
        { class: "inv-list" },
        variantMeta.invariants.map((text, k) => {
          const ok = results ? results[k].ok : null;
          const mark = ok === true ? ["ok", "✓"] : ok === false ? ["bad", "✗"] : ["na", "–"];
          return h("li", {}, h("span", { class: "inv-mark " + mark[0], "aria-label": mark[0] }, mark[1]), h("span", {}, text));
        }),
      ),
    );
  }

  window.AlgoViz = Object.assign(window.AlgoViz || {}, {
    render: { h, pyRepr, codeListing, pointerColors, arrayWidget, variablesTable, conditionCard, invariantsCard },
  });
})();

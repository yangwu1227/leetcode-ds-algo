"""
Headless browser test of the shared web player against every generated bundle.

For each page the test renders every step of every variant and case and checks that the DOM
agrees with the trace data: the highlighted Python and C++ lines, the pointer markers, the
step counter, keyboard stepping, and backward stepping. It is skipped when Chrome is absent.
Set `CHROME` to a browser binary to override discovery.
"""

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Optional

from visualizer import build
from visualizer.tracer.bundle import REPO_ROOT

WEB = REPO_ROOT / "visualizer" / "web"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

CHECK_SCRIPT = r"""
const report = (data) => {
  const pre = document.createElement("pre");
  pre.id = "report";
  pre.textContent = JSON.stringify(data);
  document.body.append(pre);
};
try {
  const bundle = window.ALGOVIZ_BUNDLE;
  const api = AlgoViz.mount(document.getElementById("app"), bundle);
  const failures = [];
  let rendered = 0;
  const expectLine = (lang, expected, where) => {
    const row = document.querySelector(".code-line.executed");
    const actual = row ? Number(row.dataset.line) : null;
    if ((expected || null) !== actual) failures.push(`${where} ${lang}: expected line ${expected} got ${actual}`);
  };
  for (const variant of bundle.variants) {
    api.selectVariant(variant.key);
    for (const c of bundle.cases) {
      api.selectCase(c.key);
      const steps = variant.traces[c.key].steps;
      for (const lang of variant.hasCpp ? ["python", "cpp"] : ["python"]) {
        api.selectLang(lang);
        for (let k = 0; k < steps.length; k += 1) {
          api.go(k);
          rendered += 1;
          const where = `${variant.key}/${c.key}/${k}`;
          const step = steps[k];
          expectLine(lang, k === 0 ? null : lang === "cpp" ? step.cpp : step.line, where);
          const expectedPointers = Object.values(step.arrays || {}).reduce((n, a) => n + Object.keys(a.p || {}).length, 0);
          const shownPointers = document.querySelectorAll(".ptr:not(.ghost)").length;
          if (expectedPointers !== shownPointers) failures.push(`${where}: ${shownPointers} pointers shown, expected ${expectedPointers}`);
          const counter = document.querySelector(".step-count").textContent;
          if (counter !== `${k} / ${steps.length - 1}`) failures.push(`${where}: counter ${counter}`);
          if (step.ret && !document.querySelector(".result-card")) failures.push(`${where}: missing return card`);
        }
      }
      api.selectLang("python");
    }
  }
  api.selectVariant(bundle.variants[0].key);
  api.selectCase(bundle.cases[0].key);
  api.go(0);
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
  if (api.state.index !== 2) failures.push(`ArrowRight moved to ${api.state.index}`);
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
  if (api.state.index !== 1) failures.push(`ArrowLeft moved to ${api.state.index}`);
  const before = document.querySelector(".state-pane").innerHTML;
  api.go(2);
  api.go(1);
  if (document.querySelector(".state-pane").innerHTML !== before) failures.push("Stepping back did not restore the same view");
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true }));
  if (!api.state.playing) failures.push("Space did not start playback");
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true }));
  if (api.state.playing) failures.push("Space did not pause playback");
  const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  report({ rendered, failures: failures.slice(0, 20), failureCount: failures.length, overflow });
} catch (error) {
  report({ crash: String(error && error.stack || error) });
}
"""


def find_chrome() -> Optional[str]:
    """
    Locates a Chrome or Chromium binary.

    Returns
    -------
    Optional[str]
        The binary path, or None if no browser is available.
    """
    for candidate in (os.environ.get("CHROME"), MAC_CHROME):
        if candidate and Path(candidate).exists():
            return candidate
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


class WebPlayerTests(unittest.TestCase):
    """
    Renders every generated bundle in headless Chrome.
    """

    def test_every_step_renders_consistently(self) -> None:
        chrome = find_chrome()
        if chrome is None:
            self.skipTest("Chrome is not installed; set CHROME to enable this test")
        for spec_path in build.discover_specs(REPO_ROOT):
            key = spec_path.stem.removesuffix("_spec")
            bundle = spec_path.parent / f"{key}.bundle.js"
            with self.subTest(spec=spec_path.name), tempfile.TemporaryDirectory() as tmp:
                self.assertTrue(bundle.exists(), "Run python3.12 -m visualizer.build first")
                page = Path(tmp) / "check.html"
                scripts = [bundle, WEB / "render.js", WEB / "runtime.js", WEB / "player.js"]
                page.write_text(
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width, initial-scale=1'>"
                    f"<link rel='stylesheet' href='{(WEB / 'player.css').as_uri()}'></head><body>"
                    "<div id='app' class='app'></div>"
                    + "".join(f"<script src='{path.as_uri()}'></script>" for path in scripts)
                    + f"<script>{CHECK_SCRIPT}</script></body></html>",
                    encoding="utf-8",
                )
                result = subprocess.run(
                    [
                        chrome,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-first-run",
                        f"--user-data-dir={Path(tmp) / 'profile'}",
                        "--allow-file-access-from-files",
                        "--window-size=1280,900",
                        "--virtual-time-budget=10000",
                        "--dump-dom",
                        page.as_uri(),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                match = re.search(r'<pre id="report">(.*?)</pre>', result.stdout, re.S)
                assert match is not None, f"No report from the page; stderr: {result.stderr[-500:]}"
                report = json.loads(html.unescape(match.group(1)))
                self.assertNotIn("crash", report, report.get("crash"))
                self.assertEqual(report["failures"], [], f"{report['failureCount']} failures")
                self.assertGreater(report["rendered"], 0)
                self.assertLessEqual(report["overflow"], 0, "The page scrolls horizontally")


if __name__ == "__main__":
    unittest.main()

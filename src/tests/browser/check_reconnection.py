"""Browser regressions for transient LAN reconnection and prompt reconciliation.

Requires the optional Playwright package and an existing Chromium installation.
Uses the real static HTML/CSS/JavaScript and a deterministic synthetic HTTP API;
no Kivy host, Ollama service, or network connection is required.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright


DEFAULT_STATE = {
    "game": 1,
    "round": 1,
    "turn": 0,
    "turns_per_round": 8,
    "total_rounds": 2,
    "round_active": False,
    "phase": "waiting_prompts",
    "model": "smollm2:latest",
    "player_id": 1,
    "players": [{"id": 1, "ready": False}, {"id": 2, "ready": False}],
    "bots": [
        {"id": 1, "x": 0.2, "y": 0.3, "rot": 0, "health": 30, "shield": True, "last_cmd": "M"},
        {"id": 2, "x": 0.8, "y": 0.7, "rot": 180, "health": 30, "shield": False, "last_cmd": "S0"},
    ],
}

INIT_SCRIPT = r"""
(() => {
  window.__serverState = __INITIAL_STATE__;
  const timers = new Map();
  let now = 0;
  let nextTimerId = 1;
  const flush = async () => { for (let i = 0; i < 30; i += 1) await Promise.resolve(); };

  window.setTimeout = (callback, delay = 0, ...args) => {
    const id = nextTimerId++;
    const ms = Math.max(0, Number(delay) || 0);
    timers.set(id, { id, at: now + ms, callback, args });
    return id;
  };
  window.clearTimeout = id => timers.delete(id);
  window.__clock = {
    async advance(ms) {
      const target = now + Math.max(0, Number(ms) || 0);
      let guard = 0;
      while (true) {
        await flush();
        const next = [...timers.values()]
          .filter(timer => timer.at <= target)
          .sort((a, b) => a.at - b.at || a.id - b.id)[0];
        if (!next) break;
        if (++guard > 1000) throw new Error("Fake clock runaway");
        timers.delete(next.id);
        now = next.at;
        try {
          const result = next.callback(...next.args);
          if (result && typeof result.then === "function") result.catch(() => {});
        } catch (error) {
          window.__timerErrors.push(String(error));
        }
      }
      now = target;
      await flush();
    },
    nextDelay() {
      if (!timers.size) return null;
      return Math.max(0, Math.min(...[...timers.values()].map(timer => timer.at)) - now);
    },
    count() { return timers.size; },
    now() { return now; }
  };

  window.__timerErrors = [];
  window.__getPlans = [];
  window.__postPlans = [];
  window.__requests = [];
  window.__postRequestCount = 0;
  window.__activeGets = 0;
  window.__maxActiveGets = 0;
  window.__queueGetPlan = plan => window.__getPlans.push(plan);
  window.__queuePostPlan = plan => window.__postPlans.push(plan);

  window.fetch = (url, options = {}) => {
    const method = options.method || "GET";
    const isGet = method === "GET";
    const queue = isGet ? window.__getPlans : window.__postPlans;
    const plan = queue.length ? queue.shift() : { kind: "response", status: 200 };
    window.__requests.push({ url, method, at: now });
    if (method === "POST") window.__postRequestCount += 1;
    if (isGet) {
      window.__activeGets += 1;
      window.__maxActiveGets = Math.max(window.__maxActiveGets, window.__activeGets);
    }

    return new Promise((resolve, reject) => {
      let settled = false;
      const signal = options.signal;
      const finish = () => {
        if (settled) return false;
        settled = true;
        if (isGet) window.__activeGets -= 1;
        if (signal) signal.removeEventListener("abort", onAbort);
        return true;
      };
      const onAbort = () => {
        if (finish()) reject(new DOMException("The operation was aborted", "AbortError"));
      };
      if (signal) {
        if (signal.aborted) {
          onAbort();
          return;
        }
        signal.addEventListener("abort", onAbort, { once: true });
      }
      if (plan.kind === "hang") return;

      queueMicrotask(() => {
        if (settled) return;
        if (plan.state) window.__serverState = plan.state;
        if (plan.kind === "reject") {
          if (finish()) reject(new TypeError("Failed to fetch"));
          return;
        }
        const status = plan.status === undefined ? 200 : plan.status;
        const payload = Object.prototype.hasOwnProperty.call(plan, "payload")
          ? plan.payload
          : (isGet ? window.__serverState : { accepted: true, waiting_for_opponent: true });
        if (finish()) {
          resolve({
            ok: status >= 200 && status < 300,
            status,
            json: async () => payload
          });
        }
      });
    });
  };
})();
"""


class ReconnectionBrowserTests(unittest.TestCase):
    browser = None
    web_root = None
    chromium = None

    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            executable_path=str(cls.chromium) if cls.chromium else None,
            headless=True,
        )

    @classmethod
    def tearDownClass(cls):
        if cls.browser:
            cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.page.set_default_timeout(5000)
        self.page_errors = []
        self.console_errors = []
        self.page.on("pageerror", lambda error: self.page_errors.append(str(error)))
        self.page.on(
            "console",
            lambda message: self.console_errors.append(message.text)
            if message.type == "error" else None,
        )
        self.load(connect=self._testMethodName != "test_initial_connecting_to_connected")

    def tearDown(self):
        self.assert_no_browser_errors()
        self.page.close()

    def load(self, initial_state=None, *, connect=True):
        state = initial_state or DEFAULT_STATE
        script = INIT_SCRIPT.replace("__INITIAL_STATE__", json.dumps(state, separators=(",", ":")))
        html = (self.web_root / "index.html").read_text(encoding="utf-8")
        html = html.replace("<body>", "<body><script>" + script + "</script>", 1)
        css = (self.web_root / "styles.css").read_text(encoding="utf-8")
        html = html.replace(
            '<link rel="stylesheet" href="/assets/styles.css">',
            "<style>" + css + "</style>",
        )
        for filename in ("translations.js", "app.js"):
            html = html.replace(
                f'<script src="/assets/{filename}" defer></script>',
                "<script>" + (self.web_root / filename).read_text(encoding="utf-8") + "</script>",
            )
        self.page.set_content(html)
        if connect:
            self.connect()

    def connect(self):
        self.page.evaluate("window.__clock.advance(0)")
        self.page.wait_for_function(
            "document.querySelector('#connection').textContent === 'Connected'"
        )

    def state(self, **changes):
        state = json.loads(json.dumps(DEFAULT_STATE))
        for key, value in changes.items():
            state[key] = value
        return state

    def queue_get(self, plan):
        self.page.evaluate("plan => window.__queueGetPlan(plan)", plan)

    def queue_post(self, plan):
        self.page.evaluate("plan => window.__queuePostPlan(plan)", plan)

    def advance(self, milliseconds):
        self.page.evaluate("ms => window.__clock.advance(ms)", milliseconds)

    def next_delay(self):
        return self.page.evaluate("window.__clock.nextDelay()")

    def assert_no_browser_errors(self):
        self.assertEqual(self.page_errors, [], f"Unhandled page errors: {self.page_errors}")
        self.assertEqual(self.console_errors, [], f"Console errors: {self.console_errors}")
        timer_errors = self.page.evaluate("window.__timerErrors")
        self.assertEqual(timer_errors, [], f"Timer errors: {timer_errors}")

    def test_initial_connecting_to_connected(self):
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connecting")
        self.assertEqual(self.page.locator("#connection").get_attribute("role"), "status")
        self.assertEqual(self.page.locator("#connection").get_attribute("aria-live"), "polite")
        self.connect()
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")
        self.assertEqual(self.page.locator("#identity").inner_text(), "You are playing as Player 1")

    def test_connected_to_reconnecting_after_network_failure(self):
        self.page.locator('[data-language="es"]').click()
        self.queue_get({"kind": "reject"})
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Reconectando")
        self.assertEqual(self.next_delay(), 800)

    def test_backoff_sequence_800_1600_3200_5000(self):
        delay_to_next_attempt = 800
        for expected in (800, 1600, 3200, 5000):
            self.queue_get({"kind": "reject"})
            self.advance(delay_to_next_attempt)
            self.assertEqual(self.next_delay(), expected)
            delay_to_next_attempt = expected

    def test_backoff_is_capped_at_5000(self):
        delay_to_next_attempt = 800
        for _ in range(6):
            self.queue_get({"kind": "reject"})
            self.advance(delay_to_next_attempt)
            delay_to_next_attempt = self.next_delay()
        self.assertEqual(delay_to_next_attempt, 5000)
        self.queue_get({"kind": "reject"})
        self.advance(5000)
        self.assertEqual(self.next_delay(), 5000)

    def test_backoff_resets_after_success(self):
        self.queue_get({"kind": "reject"})
        self.advance(800)
        self.queue_get({"kind": "reject"})
        self.advance(800)
        self.assertEqual(self.next_delay(), 1600)
        self.queue_get({"kind": "response", "status": 200, "state": DEFAULT_STATE})
        self.advance(1600)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")
        self.assertEqual(self.next_delay(), 800)

    def test_state_timeout_aborts_request_and_retries(self):
        self.queue_get({"kind": "hang"})
        self.advance(800)
        self.assertEqual(self.page.evaluate("window.__activeGets"), 1)
        self.assertEqual(self.next_delay(), 8000)
        self.advance(8000)
        self.assertEqual(self.page.evaluate("window.__activeGets"), 0)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Reconnecting")
        self.assertEqual(self.next_delay(), 800)
        self.queue_get({"kind": "response", "status": 200, "state": DEFAULT_STATE})
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")

    def test_no_parallel_state_requests_or_duplicate_timers(self):
        self.queue_get({"kind": "hang"})
        self.advance(800)
        self.assertEqual(self.page.evaluate("window.__activeGets"), 1)
        self.assertEqual(self.page.evaluate("window.__clock.count()"), 1)
        self.advance(8000)
        self.assertEqual(self.page.evaluate("window.__maxActiveGets"), 1)
        self.assertEqual(self.page.evaluate("window.__activeGets"), 0)
        self.assertEqual(self.page.evaluate("window.__clock.count()"), 1)

    def test_http_503_is_recoverable(self):
        self.queue_get({
            "kind": "response", "status": 503,
            "payload": {"error": "temporary", "error_code": "engine_timeout"},
        })
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Reconnecting")
        self.assertEqual(self.next_delay(), 800)
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")

    def test_invalid_token_is_terminal(self):
        self.page.locator('[data-language="es"]').click()
        self.queue_get({
            "kind": "response", "status": 403,
            "payload": {"error": "Invalid invitation link.", "error_code": "invalid_token"},
        })
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Enlace de invitación inválido.")
        self.assertEqual(self.page.evaluate("window.__clock.count()"), 0)
        requests = self.page.evaluate("window.__requests.length")
        self.advance(20000)
        self.assertEqual(self.page.evaluate("window.__requests.length"), requests)
        self.assertTrue(self.page.locator("#prompt").is_disabled())

    def test_unclassified_http_4xx_is_terminal_not_retried(self):
        self.queue_get({
            "kind": "response", "status": 400,
            "payload": {"error": "Bad request", "error_code": "invalid_payload"},
        })
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connection error")
        self.assertEqual(self.page.evaluate("window.__clock.count()"), 0)
        requests = self.page.evaluate("window.__requests.length")
        self.advance(10000)
        self.assertEqual(self.page.evaluate("window.__requests.length"), requests)

    def test_recovers_after_multiple_failures_with_same_player_identity(self):
        for plan, delay in (({"kind": "reject"}, 800), (
            {"kind": "response", "status": 503, "payload": {"error_code": "engine_error"}}, 800
        ), ({"kind": "reject"}, 1600)):
            self.queue_get(plan)
            self.advance(delay)
            self.assertEqual(self.page.locator("#connection").inner_text(), "Reconnecting")
        self.queue_get({"kind": "response", "status": 200, "state": DEFAULT_STATE})
        self.advance(3200)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")
        self.assertEqual(self.page.locator("#identity").inner_text(), "You are playing as Player 1")

    def test_player_identity_change_is_terminal(self):
        changed = self.state(player_id=2)
        self.queue_get({"kind": "response", "status": 200, "state": changed})
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connection error")
        self.assertIn("identity changed", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.__clock.count()"), 0)
        self.assertEqual(self.page.locator("#identity").inner_text(), "You are playing as Player 1")

    def test_latest_snapshot_is_rendered_after_reconnection(self):
        self.queue_get({"kind": "reject"})
        self.advance(800)
        updated = self.state()
        updated["bots"][0]["x"] = 0.55
        self.queue_get({"kind": "response", "status": 200, "state": updated})
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")
        self.assertIn("X: 0.550", self.page.locator("#position-1").inner_text())
        self.assertAlmostEqual(
            self.page.locator("#bot-1").evaluate("node => parseFloat(node.style.left)"), 55.0, places=6
        )

    def test_prompt_text_survives_disconnect_and_reconnect(self):
        self.queue_get({"kind": "reject"})
        self.advance(800)
        self.page.locator("#prompt").fill("Keep this draft while offline.")
        self.queue_get({"kind": "response", "status": 200, "state": DEFAULT_STATE})
        self.advance(800)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")
        self.assertEqual(self.page.locator("#prompt").input_value(), "Keep this draft while offline.")

    def test_ambiguous_post_is_not_resent_and_draft_is_retained(self):
        self.page.locator("#prompt").fill("Do not duplicate this prompt.")
        accepted = self.state()
        accepted["players"][0]["ready"] = True
        self.queue_post({"kind": "reject", "state": accepted})
        self.page.locator("#submit").click()
        self.page.wait_for_function("window.__postRequestCount === 1")
        self.advance(0)
        self.page.wait_for_function("document.querySelector('#notice').textContent.includes('server shows')")
        self.assertEqual(self.page.locator("#prompt").input_value(), "Do not duplicate this prompt.")
        self.assertEqual(self.page.evaluate("window.__postRequestCount"), 1)
        self.advance(5000)
        self.assertEqual(self.page.evaluate("window.__postRequestCount"), 1)
        self.assertTrue(self.page.locator("#submit").is_disabled())

    def test_ambiguous_post_without_acceptance_is_not_retried_automatically(self):
        self.page.locator("#prompt").fill("Keep this unconfirmed draft.")
        self.queue_post({"kind": "reject"})
        self.page.locator("#submit").click()
        self.page.wait_for_function("window.__postRequestCount === 1")
        self.advance(0)
        self.page.wait_for_function("document.querySelector('#notice').textContent.includes('not confirmed')")
        self.assertEqual(self.page.locator("#prompt").input_value(), "Keep this unconfirmed draft.")
        self.assertEqual(self.page.evaluate("window.__postRequestCount"), 1)
        self.assertTrue(self.page.locator("#submit").is_enabled())
        self.advance(5000)
        self.assertEqual(self.page.evaluate("window.__postRequestCount"), 1)

    def test_409_duplicate_prompt_and_round_active_are_domain_conflicts(self):
        self.page.locator("#prompt").fill("Keep after duplicate conflict.")
        duplicate_state = self.state()
        duplicate_state["players"][0]["ready"] = True
        self.queue_post({
            "kind": "response", "status": 409,
            "payload": {"error_code": "duplicate_prompt"}, "state": duplicate_state,
        })
        self.page.locator("#submit").click()
        self.page.wait_for_function("window.__postRequestCount === 1")
        self.advance(0)
        self.page.wait_for_function("document.querySelector('#notice').textContent.includes('already submitted')")
        self.assertEqual(self.page.locator("#prompt").input_value(), "Keep after duplicate conflict.")
        self.assertTrue(self.page.locator("#submit").is_disabled())

        self.page.close()
        self.page = self.browser.new_page()
        self.page.set_default_timeout(5000)
        self.page_errors = []
        self.console_errors = []
        self.page.on("pageerror", lambda error: self.page_errors.append(str(error)))
        self.page.on("console", lambda message: self.console_errors.append(message.text)
                    if message.type == "error" else None)
        self.load()
        self.page.locator("#prompt").fill("Keep after active-round conflict.")
        active_state = self.state(round=2, round_active=True, phase="running")
        self.queue_post({
            "kind": "response", "status": 409,
            "payload": {"error_code": "round_active"}, "state": active_state,
        })
        self.page.locator("#submit").click()
        self.page.wait_for_function("window.__postRequestCount === 1")
        self.advance(0)
        self.page.wait_for_function("document.querySelector('#notice').textContent.includes('already running')")
        self.assertEqual(self.page.locator("#prompt").input_value(), "Keep after active-round conflict.")
        self.assertTrue(self.page.locator("#submit").is_disabled())

    def test_no_unhandled_console_or_page_errors_during_recovery(self):
        self.queue_get({"kind": "reject"})
        self.advance(800)
        self.queue_get({
            "kind": "response", "status": 503,
            "payload": {"error_code": "engine_timeout"},
        })
        self.advance(800)
        self.queue_get({"kind": "response", "status": 200, "state": DEFAULT_STATE})
        self.advance(1600)
        self.assertEqual(self.page.locator("#connection").inner_text(), "Connected")
        self.assert_no_browser_errors()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-root", required=True, type=Path)
    parser.add_argument("--chromium", type=Path, help="Existing Chromium executable; otherwise use Playwright's browser")
    args = parser.parse_args()
    if not args.web_root.is_dir():
        parser.error(f"Web root does not exist: {args.web_root}")
    for filename in ("index.html", "styles.css", "translations.js", "app.js"):
        if not (args.web_root / filename).is_file():
            parser.error(f"Missing web asset: {args.web_root / filename}")
    ReconnectionBrowserTests.web_root = args.web_root.resolve()
    ReconnectionBrowserTests.chromium = args.chromium.resolve() if args.chromium else None
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReconnectionBrowserTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"{result.testsRun - len(result.failures) - len(result.errors)}/{result.testsRun} reconnection browser tests passed")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

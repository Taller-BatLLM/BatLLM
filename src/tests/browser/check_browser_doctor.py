"""Standalone Doctor regressions; no Playwright, Kivy or pytest required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

DOCTOR = Path(__file__).resolve().parents[3] / 'scripts/testing/browser_doctor.py'


class BrowserDoctorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        web = self.root / 'src/network/web'
        web.mkdir(parents=True)
        for name in ('index.html', 'styles.css', 'translations.js', 'app.js'):
            (web / name).touch()
        checker = self.root / 'src/tests/browser/check_responsive.py'
        checker.parent.mkdir(parents=True)
        checker.touch()

    def report(self, *args):
        # -S excludes site-packages: deterministic missing optional dependency.
        proc = subprocess.run([sys.executable, '-I', '-S', str(DOCTOR),
                               '--repo-root', str(self.root), '--json', *args],
                              capture_output=True, text=True, timeout=30, check=False)
        report = json.loads(proc.stdout)
        return proc.returncode, report, {c['name']: c['status'] for c in report['checks']}

    def test_missing_playwright_blocks_not_product_failure(self):
        code, report, checks = self.report()
        self.assertEqual(code, 1)
        self.assertEqual(report['state'], 'BLOCKED')
        self.assertEqual(report['product_validation'], 'NOT_RUN')
        self.assertEqual(checks['playwright'], 'FAIL')
        self.assertEqual(checks['chromium_launch'], 'NOT_CHECKED')
        self.assertEqual(checks['web_assets'], 'PASS')

    def test_missing_asset_detected(self):
        (self.root / 'src/network/web/styles.css').unlink()
        code, _, checks = self.report()
        self.assertEqual(code, 1)
        self.assertEqual(checks['web_assets'], 'FAIL')

    def test_invalid_explicit_browser_detected(self):
        code, _, checks = self.report('--chromium', str(self.root / 'missing-browser'))
        self.assertEqual(code, 1)
        self.assertEqual(checks['chromium_path'], 'FAIL')
        self.assertEqual(checks['chromium_launch'], 'NOT_CHECKED')

    def test_missing_checker_detected(self):
        (self.root / 'src/tests/browser/check_responsive.py').unlink()
        code, _, checks = self.report()
        self.assertEqual(code, 1)
        self.assertEqual(checks['responsive_checker'], 'FAIL')


if __name__ == '__main__':
    unittest.main(verbosity=2)

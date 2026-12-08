"""Read-only preflight for the optional LAN browser regression environment."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
ASSETS = ('index.html', 'styles.css', 'translations.js', 'app.js')


def git_value(root, *args):
    try:
        result = subprocess.run(['git', '--no-optional-locks', '-C', str(root), *args],
                                capture_output=True, text=True, timeout=5, check=False)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def diagnose(root: Path, chromium: Path | None = None) -> dict:
    root = root.resolve()
    checks = []

    def add(name, status, detail):
        checks.append(dict(name=name, status=status, detail=str(detail)))

    version = sys.version_info[:2]
    supported = (3, 10) <= version <= (3, 12)
    add('python', 'PASS' if supported else 'WARN',
        f'{platform.python_version()} ({sys.executable})' +
        ('' if supported else '; outside BatLLM supported Python 3.10–3.12; browser-only check'))
    web = root / 'src/network/web'
    missing = [name for name in ASSETS if not (web / name).is_file()]
    add('web_assets', 'FAIL' if missing else 'PASS',
        'Missing: ' + ', '.join(missing) if missing else str(web))
    checker = root / 'src/tests/browser/check_responsive.py'
    add('responsive_checker', 'PASS' if checker.is_file() else 'FAIL', str(checker))
    sha = git_value(root, 'rev-parse', 'HEAD')
    branch = git_value(root, 'rev-parse', '--abbrev-ref', 'HEAD')
    status = git_value(root, 'status', '--porcelain')
    add('git', 'PASS' if sha and status is not None else 'WARN',
        f'{branch or "unknown"} {sha or "unknown"}; ' +
        ('status unavailable' if status is None else 'dirty' if status else 'clean'))
    explicit = chromium.resolve() if chromium is not None else None
    if explicit is not None and not explicit.is_file():
        add('chromium_path', 'FAIL', f'Executable not found: {explicit}')
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        add('playwright', 'FAIL', f'{type(exc).__name__}: {exc}; use the same Python for installation and testing')
        if explicit is None or explicit.is_file():
            add('chromium_path', 'NOT_CHECKED', 'Playwright import failed')
        add('chromium_launch', 'NOT_CHECKED', 'Playwright import failed')
    else:
        try:
            pw_version = importlib.metadata.version('playwright')
        except importlib.metadata.PackageNotFoundError:
            pw_version = 'unknown'
        add('playwright', 'PASS', pw_version)
        if explicit is not None and not explicit.is_file():
            add('chromium_launch', 'NOT_CHECKED', 'Invalid explicit executable')
        else:
            try:
                with sync_playwright() as pw:
                    executable = explicit or Path(pw.chromium.executable_path)
                    # Playwright may launch its separate headless-shell executable.
                    # The actual launch, not this informational path, is authoritative.
                    add('chromium_path', 'PASS' if executable.is_file() else 'WARN', executable)
                    browser = pw.chromium.launch(executable_path=str(explicit) if explicit else None,
                                                 headless=True, timeout=10000)
                    try:
                        page = browser.new_page()
                        page.set_content('<title>Browser Doctor</title><p id="probe">ready</p>', timeout=5000)
                        if page.locator('#probe').inner_text(timeout=5000) != 'ready':
                            raise RuntimeError('Unexpected browser probe result')
                        browser_version = browser.version
                    finally:
                        browser.close()
                    add('chromium_launch', 'PASS', f'Chromium {browser_version}; offline DOM probe')
            except Exception as exc:
                add('chromium_launch', 'FAIL', f'{type(exc).__name__}: {exc}')
    ready = not any(c['status'] in ('FAIL', 'NOT_CHECKED') for c in checks)
    return dict(schema_version=1, state='READY' if ready else 'BLOCKED',
                python=sys.executable, repository=str(root), branch=branch, head_sha=sha,
                worktree_dirty=None if status is None else bool(status), checks=checks,
                product_validation='NOT_RUN')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo-root', type=Path, default=REPO)
    parser.add_argument('--chromium', type=Path, help='Same executable override as check_responsive.py')
    parser.add_argument('--json', action='store_true', help='Print machine-readable report to stdout')
    args = parser.parse_args(argv)
    report = diagnose(args.repo_root, args.chromium)
    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        for check in report['checks']:
            print(f"{check['status']:11} {check['name']}: {check['detail']}")
        print(f"Browser environment: {report['state']} | Product validation: NOT_RUN")
    return 0 if report['state'] == 'READY' else 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Regression tests for Settings and the minimum window size (issue #5).

CI runs without a real window provider (``KIVY_WINDOW=mock``), so building the
kv widget trees is not possible there. These tests parse the kv files without
instantiating widgets and check the structure that keeps controls visible.
"""

from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

from kivy.lang.parser import Parser

from util.paths import view_path


def _rules(kv_name):
    """Parse a kv file without building widgets; return {rule_name: rule}."""
    content = view_path(kv_name).read_text(encoding="utf-8")
    return {selector.key: rule for selector, rule in Parser(content=content).rules}


def _walk(rule):
    """Yield a rule and all of its descendants."""
    yield rule
    for child in rule.children:
        yield from _walk(child)


def _prop(rule, name):
    """Return a property's raw kv text, or None if the rule does not set it."""
    prop = rule.properties.get(name)
    return prop.value if prop else None


def test_settings_controls_live_inside_a_scrollview() -> None:
    screen = _rules("settings_screen.kv")["settingsscreen"]

    scrolls = [rule for rule in _walk(screen) if rule.name == "ScrollView"]
    assert len(scrolls) == 1
    (content,) = scrolls[0].children
    assert _prop(content, "size_hint_y") == "None"
    assert _prop(content, "height") == "self.minimum_height"

    controls = ("Slider", "CheckBox")
    all_controls = [rule for rule in _walk(screen) if rule.name in controls]
    scrolled_controls = [rule for rule in _walk(scrolls[0]) if rule.name in controls]
    assert all_controls
    assert len(scrolled_controls) == len(all_controls)


def test_settings_action_buttons_stay_outside_the_scrollview() -> None:
    screen = _rules("settings_screen.kv")["settingsscreen"]
    (scroll,) = [rule for rule in _walk(screen) if rule.name == "ScrollView"]

    actions = {"cancel_btn", "default_btn", "set_btn", "ollama_btn"}
    assert actions <= {rule.id for rule in _walk(screen)}
    assert not actions & {rule.id for rule in _walk(scroll)}


def test_main_sets_minimum_window_size(monkeypatch) -> None:
    import_window = SimpleNamespace(
        size=(1280, 720),
        bind=lambda *args, **kwargs: None,
        unbind=lambda *args, **kwargs: None,
    )
    monkeypatch.setattr("kivy.lang.Builder.load_file", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("util.paths.register_kivy_resource_paths", lambda: None)
    monkeypatch.setattr("kivy.core.window.Window", import_window, raising=False)
    monkeypatch.setattr("kivymd.theming.Window", import_window, raising=False)
    if "main" in sys.modules:
        main_module = importlib.reload(sys.modules["main"])
    else:
        main_module = importlib.import_module("main")

    window = SimpleNamespace(maximize=lambda: None)
    monkeypatch.setattr(main_module, "Window", window)
    # Never write the user's Kivy config.ini or start the real application.
    monkeypatch.setattr(
        main_module, "Config", SimpleNamespace(set=lambda *_args: None, write=lambda: None)
    )
    monkeypatch.setattr(main_module, "BatLLM", lambda: SimpleNamespace(run=lambda: None))

    assert main_module.main() == 0
    assert (window.minimum_width, window.minimum_height) == (800, 600)

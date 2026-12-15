import contextlib
import importlib
import io
import os
import plistlib
import unittest
from unittest.mock import patch

import action
import pass_core

_INFO_PLIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "info.plist")
_GITHUB_ENTRY = {"id": "s:i", "name": "GitHub", "username": "alice",
                 "url": "https://github.com", "domain": "github.com", "vault": "v"}


def _import_search():
    with patch.object(pass_core, "_CLI", "/usr/bin/pass-cli"):
        return importlib.import_module("search")


class ClipboardTimeoutTests(unittest.TestCase):
    def test_defaults_to_30_when_unset(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(pass_core.clipboard_timeout(), 30)

    def test_reads_configured_seconds(self):
        with patch.dict(os.environ, {"clipboard_timeout": "45"}):
            self.assertEqual(pass_core.clipboard_timeout(), 45)

    def test_zero_disables_clearing(self):
        with patch.dict(os.environ, {"clipboard_timeout": "0"}):
            self.assertEqual(pass_core.clipboard_timeout(), 0)

    def test_falls_back_to_30_on_invalid_values(self):
        for bad in ("", "abc", "-5", "1.5"):
            with self.subTest(value=bad), patch.dict(os.environ, {"clipboard_timeout": bad}):
                self.assertEqual(pass_core.clipboard_timeout(), 30)


class FaviconsEnabledTests(unittest.TestCase):
    def test_enabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(pass_core.favicons_enabled())

    def test_follows_checkbox(self):
        with patch.dict(os.environ, {"load_favicons": "1"}):
            self.assertTrue(pass_core.favicons_enabled())
        with patch.dict(os.environ, {"load_favicons": "0"}):
            self.assertFalse(pass_core.favicons_enabled())


class CopySecretTests(unittest.TestCase):
    def _run(self, env):
        with patch.dict(os.environ, env, clear=True), \
                patch.object(action, "get_password", return_value="secret"), \
                patch.object(action, "get_totp", return_value="123456"), \
                patch.object(action, "clipboard_set") as clipboard, \
                patch.object(action, "notify") as notify:
            action.run()
        return clipboard, notify

    def test_password_clears_after_configured_timeout(self):
        clipboard, notify = self._run({"action": "password", "item_id": "s:i", "clipboard_timeout": "10"})
        clipboard.assert_called_once_with("secret", clear_after=10)
        notify.assert_called_once_with("Password copied (clears in 10s)")

    def test_totp_uses_default_timeout(self):
        clipboard, notify = self._run({"action": "totp", "item_id": "s:i"})
        clipboard.assert_called_once_with("123456", clear_after=30)
        notify.assert_called_once_with("TOTP copied (clears in 30s)")

    def test_timeout_zero_keeps_clipboard(self):
        clipboard, notify = self._run({"action": "password", "item_id": "s:i", "clipboard_timeout": "0"})
        clipboard.assert_called_once_with("secret", clear_after=0)
        notify.assert_called_once_with("Password copied")


class SearchFaviconTests(unittest.TestCase):
    def _search(self, env):
        search = _import_search()
        with patch.dict(os.environ, env, clear=True), \
                patch.object(search, "search", return_value=[_GITHUB_ENTRY]), \
                patch.object(search, "icon_path", return_value=None), \
                patch.object(search, "fetch_missing_icons") as fetch, \
                patch("sys.argv", ["search.py", "git"]), \
                contextlib.redirect_stdout(io.StringIO()):
            search.run()
        return fetch

    def test_fetches_icons_by_default(self):
        self._search({}).assert_called_once_with(["github.com"])

    def test_skips_icons_when_disabled(self):
        self._search({"load_favicons": "0"}).assert_not_called()


class InfoPlistTests(unittest.TestCase):
    def setUp(self):
        with open(_INFO_PLIST, "rb") as f:
            self.plist = plistlib.load(f)

    def _settings(self):
        return {c["variable"]: c for c in self.plist["userconfigurationconfig"]}

    def test_declares_configurable_settings_with_defaults(self):
        settings = self._settings()
        self.assertEqual(settings["keyword"]["config"]["default"], "pp")
        self.assertEqual(settings["clipboard_timeout"]["config"]["default"], "30")
        self.assertIs(settings["load_favicons"]["config"]["default"], True)

    def test_script_filter_uses_configured_keyword(self):
        script_filter = next(o for o in self.plist["objects"]
                             if o["type"] == "alfred.workflow.input.scriptfilter")
        self.assertEqual(script_filter["config"]["keyword"], "{var:keyword}")

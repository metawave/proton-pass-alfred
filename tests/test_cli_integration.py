import json
import os
import re
import tempfile
import unittest
from unittest.mock import patch

import pass_core

_TOKEN_VARIABLE = "PROTON_PASS_PERSONAL_ACCESS_TOKEN"
_REQUIRE_VARIABLE = "REQUIRE_INTEGRATION_TESTS"
_FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
_VAULT = "alfred-ci"
_TOTP_CODE = re.compile(r"^\d{6}$")


def _fixture(name):
    with open(os.path.join(_FIXTURES, name)) as f:
        return f.read()


def _key_paths(value, prefix=""):
    if isinstance(value, dict):
        paths = set()
        for key, child in value.items():
            paths |= {f"{prefix}.{key}"} | _key_paths(child, f"{prefix}.{key}")
        return paths
    if isinstance(value, list):
        paths = set()
        for child in value:
            paths |= _key_paths(child, f"{prefix}[]")
        return paths
    return set()


class RealPassCliTests(unittest.TestCase):
    """Runs the workflow's own functions against the real Proton Pass test vault 'alfred-ci'."""

    @classmethod
    def setUpClass(cls):
        missing = "pass-cli" if not pass_core._CLI else _TOKEN_VARIABLE if not os.environ.get(_TOKEN_VARIABLE) else None
        if missing:
            if os.environ.get(_REQUIRE_VARIABLE):
                raise AssertionError(f"{missing} is missing but {_REQUIRE_VARIABLE} is set")
            raise unittest.SkipTest(f"needs pass-cli and {_TOKEN_VARIABLE} (token of the Proton Pass test account)")
        state_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(state_dir.cleanup)
        cls._patch_for_class(patch.dict(os.environ, {
            "PROTON_PASS_SESSION_DIR": state_dir.name,
            "PROTON_PASS_KEY_PROVIDER": "fs",
        }))
        cls._patch_for_class(patch.object(pass_core, "_CACHE_DIR", state_dir.name))
        cls._patch_for_class(patch.object(pass_core, "_VAULT_CACHE", os.path.join(state_dir.name, "vaults.json")))
        cls.addClassCleanup(pass_core.lock)
        if not pass_core.unlock():
            raise AssertionError("pass-cli login with the access token failed")

    @classmethod
    def _patch_for_class(cls, patcher):
        patcher.start()
        cls.addClassCleanup(patcher.stop)

    def _entry(self, title):
        return next(r for r in pass_core.search("") if r["name"] == title)

    def test_is_logged_in_after_unlock(self):
        self.assertTrue(pass_core.is_logged_in())

    def test_vault_list_contains_test_vault(self):
        self.assertIn(_VAULT, [v["name"] for v in pass_core._list_vaults()])

    def test_search_returns_all_dummy_logins_but_no_notes(self):
        names = sorted(r["name"] for r in pass_core.search(""))
        self.assertEqual(names, ["Example TOTP", "GitHub", "Mail", "Two TOTPs"])

    def test_search_maps_fields_of_login_with_urls(self):
        github = self._entry("GitHub")
        self.assertEqual(github["username"], "alice")
        self.assertEqual(github["url"], "https://github.com/login")
        self.assertEqual(github["domain"], "github.com")
        self.assertEqual(github["vault"], _VAULT)

    def test_search_uses_email_for_login_without_username(self):
        mail = self._entry("Mail")
        self.assertEqual(mail["username"], "alice@example.org")
        self.assertEqual(mail["url"], "")

    def test_search_filters_by_query(self):
        self.assertEqual([r["name"] for r in pass_core.search("totp")], ["Example TOTP", "Two TOTPs"])
        self.assertEqual(pass_core.search("no-such-login"), [])

    def test_get_password(self):
        self.assertEqual(pass_core.get_password(self._entry("GitHub")["id"]), "dummy-password-1")

    def test_get_totp_returns_six_digit_code(self):
        self.assertRegex(pass_core.get_totp(self._entry("Example TOTP")["id"]), _TOTP_CODE)

    def test_get_totp_of_item_with_several_totps_returns_primary_code(self):
        self.assertRegex(pass_core.get_totp(self._entry("Two TOTPs")["id"]), _TOTP_CODE)

    def test_get_totp_is_none_for_login_without_totp(self):
        self.assertIsNone(pass_core.get_totp(self._entry("GitHub")["id"]))

    def test_recorded_fixtures_still_have_the_structure_of_the_real_output(self):
        entry = self._entry("Example TOTP")
        share_id, _, item_id = entry["id"].partition(":")
        live = {
            "vault_list.json": pass_core._cli_run("vault", "list", "--output", "json").stdout,
            "item_list_alfred_ci.json": pass_core._cli_run(
                "item", "list", _VAULT, "--filter-type", "login", "--output", "json", "--show-secrets",
            ).stdout,
            "item_totp.json": pass_core._cli_run(
                "item", "totp", f"--share-id={share_id}", f"--item-id={item_id}", "--output", "json",
            ).stdout,
        }
        for name, output in live.items():
            with self.subTest(fixture=name):
                self.assertEqual(_key_paths(json.loads(output)), _key_paths(json.loads(_fixture(name))))

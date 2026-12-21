import contextlib
import importlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pass_core

_FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
_VAULT = "alfred-ci"


def _fixture(name):
    with open(os.path.join(_FIXTURES, name)) as f:
        return f.read()


def _ok(stdout):
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def _fake_pass_cli(*args):
    if args[:2] == ("vault", "list"):
        return _ok(_fixture("vault_list.json"))
    if args[:2] == ("item", "list"):
        return _ok(_fixture("item_list_alfred_ci.json"))
    if args[:2] == ("item", "totp"):
        return _ok(_fixture("item_totp.json"))
    if args[:2] == ("item", "view"):
        return _ok(_fixture("item_password.txt"))
    raise AssertionError(f"workflow called pass-cli unexpectedly: {args}")


class PassCliOutputContractTests(unittest.TestCase):
    """The workflow must keep working on real pass-cli output recorded in tests/fixtures."""

    def setUp(self):
        cache_dir = tempfile.TemporaryDirectory()
        self.addCleanup(cache_dir.cleanup)
        for name, value in (
            ("_CACHE_DIR", cache_dir.name),
            ("_VAULT_CACHE", os.path.join(cache_dir.name, "vaults.json")),
        ):
            patcher = patch.object(pass_core, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(pass_core, "_cli_run", side_effect=_fake_pass_cli)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_search_without_query_returns_all_logins(self):
        results = pass_core.search("")
        self.assertEqual(
            [r["name"] for r in results],
            ["GitHub", "Mail", "Example TOTP", "Two TOTPs"],
        )
        self.assertEqual({r["vault"] for r in results}, {_VAULT})

    def test_search_maps_login_fields(self):
        github = pass_core.search("github")[0]
        self.assertEqual(github["username"], "alice")
        self.assertEqual(github["url"], "https://github.com/login")
        self.assertEqual(github["domain"], "github.com")
        self.assertRegex(github["id"], r".+:.+")

    def test_search_falls_back_to_email_when_username_is_empty(self):
        mail = pass_core.search("mail")[0]
        self.assertEqual(mail["username"], "alice@example.org")
        self.assertEqual(mail["url"], "")
        self.assertIsNone(mail["domain"])

    def test_search_never_exposes_secrets(self):
        results = pass_core.search("")
        self.assertTrue(results)
        for result in results:
            self.assertNotIn("password", result)
            self.assertNotIn("totp_uri", result)
        serialized = json.dumps(results)
        for secret in ("dummy-password", "otpauth://", "JBSWY3DPEHPK3PXP", "GEZDGNBVGY3TQOJQ"):
            self.assertNotIn(secret, serialized)

    def test_alfred_items_never_expose_secrets(self):
        with patch.object(pass_core, "_CLI", "/usr/bin/pass-cli"):
            search_mod = importlib.import_module("search")
        buf = io.StringIO()
        with (
            patch.dict(os.environ, {"load_favicons": "0"}, clear=True),
            patch.object(search_mod, "icon_path", return_value=None),
            contextlib.redirect_stdout(buf),
        ):
            search_mod.run()
        output = buf.getvalue()
        items = json.loads(output)["items"]
        self.assertEqual([i["title"] for i in items], ["GitHub", "Mail", "Example TOTP", "Two TOTPs", "Log out"])
        for secret in ("dummy-password", "otpauth://", "JBSWY3DPEHPK3PXP", "GEZDGNBVGY3TQOJQ"):
            self.assertNotIn(secret, output)

    def test_get_totp_returns_the_code_not_the_uri(self):
        expected = json.loads(_fixture("item_totp.json"))["totp"]
        self.assertEqual(pass_core.get_totp("SHARE:ITEM"), expected)

    def test_get_totp_returns_primary_code_when_item_has_several(self):
        with patch.object(pass_core, "_cli_run", return_value=_ok(_fixture("item_totp_multiple.json"))):
            expected = json.loads(_fixture("item_totp_multiple.json"))["totp"]
            self.assertEqual(pass_core.get_totp("SHARE:ITEM"), expected)

    def test_get_password_removes_trailing_newline(self):
        self.assertEqual(pass_core.get_password("SHARE:ITEM"), "dummy-password-1")

    def test_search_covers_every_vault_of_the_account(self):
        two_vaults = json.dumps({"vaults": [{"name": "alfred-ci"}, {"name": "other"}]})

        def two_vault_cli(*args):
            return _ok(two_vaults) if args[:2] == ("vault", "list") else _fake_pass_cli(*args)

        with patch.object(pass_core, "_cli_run", side_effect=two_vault_cli):
            vaults = {r["vault"] for r in pass_core.search("")}
        self.assertEqual(vaults, {"alfred-ci", "other"})

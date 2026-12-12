import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pass_core

_FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def _fixture(name):
    with open(os.path.join(_FIXTURES, name)) as f:
        return f.read()


def _ok(stdout):
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


def _fake_pass_cli(*args):
    if args[:2] == ("vault", "list"):
        return _ok(_fixture("vault_list.json"))
    if args[:2] == ("item", "list"):
        vault_fixtures = {"Personal": "item_list_personal.json", "Work": "item_list_work.json"}
        return _ok(_fixture(vault_fixtures[args[2]]))
    if args[:2] == ("item", "totp"):
        return _ok(_fixture("item_totp.json"))
    if args[:2] == ("item", "view"):
        return _ok("hunter2\n")
    raise AssertionError(f"workflow called pass-cli unexpectedly: {args}")


class PassCliOutputContractTests(unittest.TestCase):
    """The workflow must keep working on the output formats recorded in tests/fixtures."""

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

    def test_search_without_query_returns_logins_of_all_vaults(self):
        results = pass_core.search("")
        self.assertEqual(
            [(r["vault"], r["name"]) for r in results],
            [("Personal", "GitHub"), ("Personal", "Mail"), ("Work", "Jira")],
        )

    def test_search_maps_login_fields(self):
        github = pass_core.search("github")[0]
        self.assertEqual(github, {
            "id": "SHARE_PERSONAL:ITEM_GITHUB",
            "name": "GitHub",
            "username": "alice",
            "url": "https://github.com/login",
            "domain": "github.com",
            "vault": "Personal",
        })

    def test_search_falls_back_to_email_when_username_is_empty(self):
        mail = pass_core.search("mail")[0]
        self.assertEqual(mail["username"], "alice@example.org")
        self.assertEqual(mail["url"], "")
        self.assertIsNone(mail["domain"])

    def test_search_matches_vault_name(self):
        self.assertEqual([r["name"] for r in pass_core.search("work")], ["Jira"])

    def test_search_never_exposes_passwords(self):
        for result in pass_core.search(""):
            self.assertNotIn("password", json.dumps(result).lower())

    def test_get_totp_reads_code_from_totp_key(self):
        self.assertEqual(pass_core.get_totp("SHARE_PERSONAL:ITEM_GITHUB"), "606440")

    def test_get_totp_reads_first_code_when_item_has_several(self):
        with patch.object(pass_core, "_cli_run", return_value=_ok(_fixture("item_totp_multiple.json"))):
            self.assertEqual(pass_core.get_totp("SHARE_PERSONAL:ITEM_GITHUB"), "119533")

    def test_get_password_returns_plain_text_output(self):
        self.assertEqual(pass_core.get_password("SHARE_PERSONAL:ITEM_GITHUB"), "hunter2")

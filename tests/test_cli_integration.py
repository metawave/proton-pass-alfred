import os
import tempfile
import unittest
from unittest.mock import patch

import pass_core

_TOKEN_VARIABLE = "PROTON_PASS_PERSONAL_ACCESS_TOKEN"


@unittest.skipUnless(
    os.environ.get(_TOKEN_VARIABLE) and pass_core._CLI,
    f"needs pass-cli and {_TOKEN_VARIABLE} (access token of a Proton Pass test account)",
)
class RealPassCliTests(unittest.TestCase):
    """Runs the workflow's own functions against the real Proton Pass backend."""

    @classmethod
    def setUpClass(cls):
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

    def test_vault_list_has_named_vaults(self):
        vaults = pass_core._list_vaults()
        self.assertTrue(vaults)
        self.assertTrue(all(v.get("name") for v in vaults))

    def test_search_returns_parsed_logins(self):
        results = pass_core.search("")
        if not results:
            self.skipTest("the test account has no login items")
        for result in results:
            self.assertRegex(result["id"], r".+:.+")
            self.assertTrue(result["name"] or result["username"])

    def test_password_can_be_fetched_for_a_login(self):
        results = pass_core.search("")
        if not results:
            self.skipTest("the test account has no login items")
        self.assertIsNotNone(pass_core.get_password(results[0]["id"]))

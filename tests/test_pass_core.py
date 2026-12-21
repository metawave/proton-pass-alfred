import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pass_core


def _cp(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class GetTotpTests(unittest.TestCase):
    def test_returns_primary_totp_field(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"totp": "606440", "totp_uri": "otpauth://..."}')):
            self.assertEqual(pass_core.get_totp("share:item"), "606440")

    def test_falls_back_to_first_value_when_no_totp_key(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"TOTP 1": "119533", "TOTP 2": "622653"}')):
            self.assertIn(pass_core.get_totp("share:item"), {"119533", "622653"})
            self.assertEqual(pass_core.get_totp("share:item"), "119533")

    def test_passes_share_and_item_id_with_json_output(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"totp": "1"}')) as m:
            pass_core.get_totp("SHARE_ABC:ITEM_XYZ")
        m.assert_called_once_with(
            "item", "totp",
            "--share-id=SHARE_ABC",
            "--item-id=ITEM_XYZ",
            "--output", "json",
        )

    def test_uses_equals_form_for_ids_with_leading_dash(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"totp": "1"}')) as m:
            pass_core.get_totp("-DASH_SHARE:-DASH_ITEM")
        args = m.call_args.args
        self.assertIn("--share-id=-DASH_SHARE", args)
        self.assertIn("--item-id=-DASH_ITEM", args)
        self.assertNotIn("-DASH_SHARE", args)
        self.assertNotIn("-DASH_ITEM", args)

    def test_returns_none_on_nonzero_returncode(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=1, stderr="boom")):
            self.assertIsNone(pass_core.get_totp("share:item"))

    def test_returns_none_on_malformed_json(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="not json")):
            self.assertIsNone(pass_core.get_totp("share:item"))

    def test_returns_none_on_empty_payload(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="{}")):
            self.assertIsNone(pass_core.get_totp("share:item"))

    def test_rejects_invalid_composite_id(self):
        for bad in ("", "no-colon", ":only-item", "only-share:"):
            with patch.object(pass_core, "_cli_run") as m:
                self.assertIsNone(pass_core.get_totp(bad))
                m.assert_not_called()


class GetPasswordTests(unittest.TestCase):
    def test_removes_trailing_newline(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="hunter2\n")) as m:
            self.assertEqual(pass_core.get_password("SHARE:ITEM"), "hunter2")
        m.assert_called_once_with(
            "item", "view", "--field", "password",
            "--share-id=SHARE", "--item-id=ITEM",
        )

    def test_removes_trailing_crlf(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="hunter2\r\n")):
            self.assertEqual(pass_core.get_password("SHARE:ITEM"), "hunter2")

    def test_preserves_leading_and_trailing_spaces(self):
        for stdout, expected in (
            ("  spaced pw  \n", "  spaced pw  "),
            ("\tsp\t\n", "\tsp\t"),
            ("pw\n\n", "pw\n"),
            ("pw", "pw"),
        ):
            with (
                self.subTest(stdout=stdout),
                patch.object(pass_core, "_cli_run", return_value=_cp(stdout=stdout)),
            ):
                self.assertEqual(pass_core.get_password("SHARE:ITEM"), expected)

    def test_returns_empty_string_for_empty_password(self):
        for stdout in ("", "\n"):
            with (
                self.subTest(stdout=stdout),
                patch.object(pass_core, "_cli_run", return_value=_cp(stdout=stdout)),
            ):
                self.assertEqual(pass_core.get_password("SHARE:ITEM"), "")

    def test_uses_equals_form_for_ids_with_leading_dash(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="pw")) as m:
            pass_core.get_password("-DASH_SHARE:-DASH_ITEM")
        args = m.call_args.args
        self.assertIn("--share-id=-DASH_SHARE", args)
        self.assertIn("--item-id=-DASH_ITEM", args)
        self.assertNotIn("-DASH_SHARE", args)
        self.assertNotIn("-DASH_ITEM", args)

    def test_returns_none_on_nonzero_returncode(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=1, stderr="boom")):
            self.assertIsNone(pass_core.get_password("share:item"))

    def test_rejects_invalid_composite_id(self):
        for bad in ("", "no-colon", ":only-item", "only-share:"):
            with patch.object(pass_core, "_cli_run") as m:
                self.assertIsNone(pass_core.get_password(bad))
                m.assert_not_called()


class OpenUrlTests(unittest.TestCase):
    def test_opens_http_and_https(self):
        for url in ("http://example.com", "https://example.com/path?q=1"):
            with patch.object(pass_core.subprocess, "run") as m:
                self.assertTrue(pass_core.open_url(url))
                m.assert_called_once_with(["open", url], check=False)

    def test_rejects_unsafe_schemes(self):
        unsafe = (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "ftp://example.com",
            "data:text/html,<script>alert(1)</script>",
            "ssh://user@host",
            "vbscript:msgbox(1)",
        )
        for url in unsafe:
            with patch.object(pass_core.subprocess, "run") as m:
                self.assertFalse(pass_core.open_url(url))
                m.assert_not_called()

    def test_rejects_empty_and_none(self):
        for url in ("", None):
            with patch.object(pass_core.subprocess, "run") as m:
                self.assertFalse(pass_core.open_url(url))
                m.assert_not_called()


class ExtractDomainTests(unittest.TestCase):
    def test_returns_first_valid_hostname(self):
        self.assertEqual(
            pass_core._extract_domain(["https://example.com/login", "https://other.com"]),
            "example.com",
        )

    def test_skips_invalid_and_returns_next_valid(self):
        self.assertEqual(
            pass_core._extract_domain(["not a url", "https://valid.example.com"]),
            "valid.example.com",
        )

    def test_returns_none_for_empty_or_none(self):
        self.assertIsNone(pass_core._extract_domain([]))
        self.assertIsNone(pass_core._extract_domain(None))

    def test_rejects_unsafe_hostnames(self):
        for uri in (
            "https://under_score.example.com",
            "https://-leading-dash.com",
            "https://exa mple.com",
            "javascript:alert(1)",
        ):
            self.assertIsNone(pass_core._extract_domain([uri]))


class ParseEntryTests(unittest.TestCase):
    def _entry(self, **overrides):
        base = {
            "id": "ITEM_ID",
            "share_id": "SHARE_ID",
            "content": {
                "title": "GitHub",
                "content": {
                    "Login": {
                        "username": "alice",
                        "email": "alice@example.com",
                        "urls": ["https://github.com/login", "https://github.com"],
                    },
                },
            },
        }
        base.update(overrides)
        return base

    def test_parses_full_entry(self):
        result = pass_core._parse_entry(self._entry(), "Personal")
        self.assertEqual(result, {
            "id": "SHARE_ID:ITEM_ID",
            "name": "GitHub",
            "username": "alice",
            "email": "alice@example.com",
            "url": "https://github.com/login",
            "urls": ["https://github.com/login", "https://github.com"],
            "domain": "github.com",
            "vault": "Personal",
            "match": "GitHub alice alice@example.com https://github.com/login https://github.com Personal",
        })

    def test_returns_none_for_non_active_state(self):
        self.assertIsNone(pass_core._parse_entry(self._entry(state="Trashed"), "v"))
        self.assertIsNotNone(pass_core._parse_entry(self._entry(state="Active"), "v"))

    def test_returns_none_when_ids_missing(self):
        self.assertIsNone(pass_core._parse_entry(self._entry(id=None), "v"))
        self.assertIsNone(pass_core._parse_entry(self._entry(share_id=None), "v"))
        self.assertIsNone(pass_core._parse_entry({}, "v"))

    def test_falls_back_from_username_to_email_without_duplicating_in_match(self):
        entry = self._entry()
        entry["content"]["content"]["Login"]["username"] = ""
        result = pass_core._parse_entry(entry, "v")
        self.assertEqual(result["username"], "alice@example.com")
        self.assertEqual(result["email"], "alice@example.com")
        self.assertEqual(result["match"].count("alice@example.com"), 1)

    def test_keeps_email_and_secondary_urls_in_match(self):
        entry = self._entry()
        entry["content"]["content"]["Login"]["urls"] = [
            "https://primary.example/login",
            "https://secondary.example/sso",
        ]
        result = pass_core._parse_entry(entry, "Work")
        self.assertEqual(result["email"], "alice@example.com")
        self.assertEqual(result["urls"], ["https://primary.example/login", "https://secondary.example/sso"])
        self.assertIn("alice@example.com", result["match"])
        self.assertIn("https://secondary.example/sso", result["match"])

    def test_handles_missing_urls(self):
        entry = self._entry()
        entry["content"]["content"]["Login"]["urls"] = []
        result = pass_core._parse_entry(entry, "v")
        self.assertEqual(result["url"], "")
        self.assertEqual(result["urls"], [])
        self.assertIsNone(result["domain"])

    def test_handles_missing_login_block(self):
        entry = {"id": "I", "share_id": "S", "content": {"title": "T", "content": {}}}
        result = pass_core._parse_entry(entry, "v")
        self.assertEqual(result, {
            "id": "S:I",
            "name": "T",
            "username": "",
            "email": "",
            "url": "",
            "urls": [],
            "domain": None,
            "vault": "v",
            "match": "T v",
        })

    def test_discards_secret_fields(self):
        entry = self._entry()
        entry["content"]["note"] = "super-secret-note"
        entry["content"]["content"]["Login"]["password"] = "super-secret-password"
        entry["content"]["content"]["Login"]["totp_uri"] = "otpauth://totp/GitHub:alice?secret=JBSWY3DPEHPK3PXP"
        entry["content"]["content"]["Login"]["passkeys"] = [{"key_id": "passkey-secret"}]
        entry["content"]["extra_fields"] = [
            {"name": "Backup 2FA", "content": {"Totp": "otpauth://totp/GitHub:backup?secret=GEZDGNBVGY3TQOJQ"}},
            {"name": "Recovery", "content": {"Hidden": "recovery-code-xyz"}},
        ]
        result = pass_core._parse_entry(entry, "Personal")
        self.assertNotIn("password", result)
        self.assertNotIn("totp_uri", result)
        serialized = json.dumps(result)
        for secret in (
            "super-secret-password",
            "super-secret-note",
            "otpauth://",
            "JBSWY3DPEHPK3PXP",
            "GEZDGNBVGY3TQOJQ",
            "passkey-secret",
            "recovery-code-xyz",
        ):
            self.assertNotIn(secret, serialized)


class ListVaultsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._cache_dir = patch.object(pass_core, "_CACHE_DIR", self._tmp.name)
        self._vault_cache = patch.object(pass_core, "_VAULT_CACHE", os.path.join(self._tmp.name, "vaults.json"))
        self._cache_dir.start()
        self._vault_cache.start()
        self.addCleanup(self._cache_dir.stop)
        self.addCleanup(self._vault_cache.stop)

    def test_unwraps_vaults_key_from_json(self):
        vaults = [{"id": "v1", "name": "Personal"}, {"id": "v2", "name": "Work"}]
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps({"vaults": vaults}))):
            self.assertEqual(pass_core._list_vaults(), vaults)

    def test_returns_empty_list_when_vaults_key_missing(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"other": []}')):
            self.assertEqual(pass_core._list_vaults(), [])

    def test_returns_none_on_cli_failure(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=1, stderr="not logged in")):
            self.assertIsNone(pass_core._list_vaults())

    def test_returns_none_on_malformed_json(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="not json")):
            self.assertIsNone(pass_core._list_vaults())

    def test_passes_output_json_flag(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"vaults": []}')) as m:
            pass_core._list_vaults()
        m.assert_called_once_with("vault", "list", "--output", "json")

    def test_writes_cache_after_successful_call(self):
        vaults = [{"id": "v1", "name": "Personal"}]
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps({"vaults": vaults}))):
            pass_core._list_vaults()
        with open(pass_core._VAULT_CACHE) as f:
            self.assertEqual(json.load(f), vaults)


class FetchVaultItemsTests(unittest.TestCase):
    def test_parses_items_and_discards_secrets(self):
        payload = {
            "items": [
                {
                    "id": "i1",
                    "share_id": "s1",
                    "content": {
                        "title": "GitHub",
                        "note": "private-note",
                        "content": {
                            "Login": {
                                "username": "alice",
                                "email": "alice@example.com",
                                "password": "hunter2-secret-password",
                                "totp_uri": "otpauth://totp/GitHub:alice?secret=JBSWY3DPEHPK3PXP",
                                "urls": ["https://github.com/login"],
                            },
                        },
                        "extra_fields": [
                            {"name": "2FA", "content": {"Totp": "otpauth://totp/GitHub:2?secret=GEZDGNBVGY3TQOJQ"}},
                        ],
                    },
                },
            ],
        }
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps(payload))):
            items = pass_core._fetch_vault_items((None, "Personal"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "s1:i1")
        self.assertEqual(items[0]["name"], "GitHub")
        self.assertEqual(items[0]["username"], "alice")
        self.assertEqual(items[0]["vault"], "Personal")
        self.assertNotIn("password", items[0])
        self.assertNotIn("totp_uri", items[0])
        serialized = json.dumps(items)
        for secret in ("hunter2-secret-password", "otpauth://", "JBSWY3DPEHPK3PXP", "GEZDGNBVGY3TQOJQ", "private-note"):
            self.assertNotIn(secret, serialized)

    def test_filters_to_active_state(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"items": []}')) as m:
            pass_core._fetch_vault_items((None, "Personal"))
        args = m.call_args.args
        self.assertEqual(args[args.index("--filter-state") + 1], "active")

    def test_skips_trashed_items(self):
        payload = {
            "items": [
                {"id": "i1", "share_id": "s1", "state": "Active", "content": {"title": "Active login"}},
                {"id": "i2", "share_id": "s1", "state": "Trashed", "content": {"title": "Deleted login"}},
                {"id": "i3", "share_id": "s1", "content": {"title": "Login without state"}},
            ],
        }
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps(payload))):
            items = pass_core._fetch_vault_items((None, "Personal"))
        self.assertEqual([i["name"] for i in items], ["Active login", "Login without state"])

    def test_skips_items_without_ids(self):
        payload = {"items": [{"id": "i1"}, {"share_id": "s1"}]}
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps(payload))):
            self.assertEqual(pass_core._fetch_vault_items((None, "Personal")), [])

    def test_returns_empty_list_for_empty_vault(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"items": []}')):
            self.assertEqual(pass_core._fetch_vault_items((None, "Personal")), [])

    def test_returns_empty_list_when_items_key_missing(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"other": []}')):
            self.assertEqual(pass_core._fetch_vault_items((None, "Personal")), [])

    def test_returns_none_on_cli_failure(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=1, stderr="boom")):
            self.assertIsNone(pass_core._fetch_vault_items((None, "Personal")))

    def test_returns_none_on_malformed_json(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout="not json")):
            self.assertIsNone(pass_core._fetch_vault_items((None, "Personal")))

    def test_returns_none_on_unexpected_json_shape(self):
        for payload in ("null", "[]", '{"items": null}'):
            with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=payload)):
                self.assertIsNone(pass_core._fetch_vault_items((None, "Personal")))

    def test_addresses_vault_by_share_id(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"items": []}')) as m:
            pass_core._fetch_vault_items(("-SHARE", "Personal"))
        m.assert_called_once_with(
            "item", "list", "--share-id=-SHARE", "--filter-type", "login", "--filter-state", "active", "--output", "json", "--show-secrets",
        )

    def test_falls_back_to_vault_name_without_share_id(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"items": []}')) as m:
            pass_core._fetch_vault_items((None, "Personal"))
        self.assertEqual(m.call_args.args[2], "Personal")

    def test_uses_vault_name_for_display(self):
        payload = {"items": [{"id": "i1", "share_id": "s1", "content": {"title": "GitHub"}}]}
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps(payload))):
            items = pass_core._fetch_vault_items(("s1", "Personal"))
        self.assertEqual(items[0]["vault"], "Personal")
        self.assertTrue(items[0]["match"].endswith("Personal"))

    def test_filters_to_login_type(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"items": []}')) as m:
            pass_core._fetch_vault_items((None, "Personal"))
        m.assert_called_once_with(
            "item", "list", "Personal",
            "--filter-type", "login", "--filter-state", "active",
            "--output", "json", "--show-secrets",
        )


class SearchTests(unittest.TestCase):
    def _items(self):
        return {
            "Personal": [
                {
                    "id": "i1",
                    "share_id": "s1",
                    "content": {
                        "title": "GitHub",
                        "content": {
                            "Login": {
                                "username": "alice",
                                "email": "alice@personal.example",
                                "password": "secret-github-password",
                                "totp_uri": "otpauth://totp/GitHub:alice?secret=JBSWY3DPEHPK3PXP",
                                "urls": ["https://github.com/login", "https://gist.github.com"],
                            },
                        },
                    },
                },
            ],
            "Work": [
                {
                    "id": "i2",
                    "share_id": "s2",
                    "content": {
                        "title": "Mail",
                        "content": {
                            "Login": {
                                "username": "",
                                "email": "alice@work.example",
                                "password": "secret-mail-password",
                                "totp_uri": "",
                                "urls": [],
                            },
                        },
                    },
                },
            ],
        }

    def _run_search(self, query=""):
        items_by_vault = self._items()
        vaults = [{"name": name} for name in items_by_vault]

        def fake_cli(*args):
            return _cp(stdout=json.dumps({"items": items_by_vault[args[2]]}))

        with (
            patch.object(pass_core, "_list_vaults", return_value=vaults),
            patch.object(pass_core, "_cli_run", side_effect=fake_cli),
        ):
            return pass_core.search(query)

    def test_does_not_match_or_expose_secrets(self):
        self.assertEqual(self._run_search("secret-github-password"), [])
        self.assertEqual(self._run_search("JBSWY3DPEHPK3PXP"), [])
        results = self._run_search("")
        serialized = json.dumps(results)
        for secret in ("secret-github-password", "secret-mail-password", "otpauth://", "JBSWY3DPEHPK3PXP"):
            self.assertNotIn(secret, serialized)
        for entry in results:
            self.assertNotIn("password", entry)
            self.assertNotIn("totp_uri", entry)

    def test_empty_query_returns_all_entries(self):
        self.assertEqual([e["name"] for e in self._run_search("")], ["GitHub", "Mail"])
        self.assertEqual([e["name"] for e in self._run_search("   ")], ["GitHub", "Mail"])

    def test_multi_word_query_matches_across_fields(self):
        self.assertEqual([e["name"] for e in self._run_search("github personal")], ["GitHub"])
        self.assertEqual([e["name"] for e in self._run_search("work mail")], ["Mail"])
        self.assertEqual(self._run_search("github work"), [])

    def test_matches_email_and_secondary_urls(self):
        self.assertEqual([e["name"] for e in self._run_search("alice@personal.example")], ["GitHub"])
        self.assertEqual([e["name"] for e in self._run_search("gist.github.com alice")], ["GitHub"])

    def test_excludes_trashed_logins_from_results(self):
        vaults = [{"name": "Personal"}]
        items = [
            {"id": "i1", "share_id": "s1", "state": "Active", "content": {"title": "GitHub"}},
            {"id": "i2", "share_id": "s1", "state": "Trashed", "content": {"title": "GitHub old"}},
        ]

        def fake_cli(*args):
            if "--filter-state" in args:
                items_returned = [i for i in items if i["state"] == "Active"]
            else:
                items_returned = items
            return _cp(stdout=json.dumps({"items": items_returned}))

        with (
            patch.object(pass_core, "_list_vaults", return_value=vaults),
            patch.object(pass_core, "_cli_run", side_effect=fake_cli) as m,
        ):
            results = pass_core.search("github")
        self.assertEqual([e["name"] for e in results], ["GitHub"])
        self.assertIn("--filter-state", m.call_args.args)

    def test_excludes_trashed_logins_even_if_cli_returns_them(self):
        items = [
            {"id": "i1", "share_id": "s1", "state": "Active", "content": {"title": "GitHub"}},
            {"id": "i2", "share_id": "s1", "state": "Trashed", "content": {"title": "GitHub old"}},
        ]
        with (
            patch.object(pass_core, "_list_vaults", return_value=[{"name": "Personal"}]),
            patch.object(pass_core, "_cli_run", return_value=_cp(stdout=json.dumps({"items": items}))),
        ):
            results = pass_core.search("")
        self.assertEqual([e["name"] for e in results], ["GitHub"])

    def test_queries_vaults_with_the_same_name_by_share_id(self):
        vaults = [
            {"name": "Personal", "share_id": "share-own"},
            {"name": "Personal", "share_id": "share-family"},
        ]
        items_by_share = {
            "--share-id=share-own": [{"id": "i1", "share_id": "share-own", "content": {"title": "Own login"}}],
            "--share-id=share-family": [{"id": "i2", "share_id": "share-family", "content": {"title": "Family login"}}],
        }
        calls = []

        def fake_cli(*args):
            calls.append(args)
            return _cp(stdout=json.dumps({"items": items_by_share.get(args[2], [])}))

        with (
            patch.object(pass_core, "_list_vaults", return_value=vaults),
            patch.object(pass_core, "_cli_run", side_effect=fake_cli),
        ):
            results = pass_core.search("")
        self.assertCountEqual([c[2] for c in calls], ["--share-id=share-own", "--share-id=share-family"])
        self.assertCountEqual(
            [(e["name"], e["vault"]) for e in results],
            [("Own login", "Personal"), ("Family login", "Personal")],
        )

    def test_falls_back_to_vault_name_for_cached_vaults_without_share_id(self):
        calls = []

        def fake_cli(*args):
            calls.append(args)
            return _cp(stdout='{"items": []}')

        with (
            patch.object(pass_core, "_list_vaults", return_value=[{"name": "Personal"}]),
            patch.object(pass_core, "_cli_run", side_effect=fake_cli),
        ):
            self.assertEqual(pass_core.search(""), [])
        self.assertEqual([c[2] for c in calls], ["Personal"])

    def test_returns_none_when_not_logged_in(self):
        with patch.object(pass_core, "_list_vaults", return_value=None):
            self.assertIsNone(pass_core.search(""))

    def _with_cached_vaults(self, vaults):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cache_path = os.path.join(tmp.name, "vaults.json")
        with open(cache_path, "w") as f:
            json.dump(vaults, f)
        cache_dir_patch = patch.object(pass_core, "_CACHE_DIR", tmp.name)
        vault_cache_patch = patch.object(pass_core, "_VAULT_CACHE", cache_path)
        cache_dir_patch.start()
        vault_cache_patch.start()
        self.addCleanup(cache_dir_patch.stop)
        self.addCleanup(vault_cache_patch.stop)
        return cache_path

    def test_returns_none_and_invalidates_cache_when_cached_vaults_all_fail(self):
        cache_path = self._with_cached_vaults([{"id": "v1", "name": "Personal"}, {"id": "v2", "name": "Work"}])
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=1, stderr="not logged in")) as cli_mock:
            result = pass_core.search("")
        self.assertIsNone(result)
        self.assertFalse(os.path.exists(cache_path))
        called_subcommands = [call.args[:2] for call in cli_mock.call_args_list]
        self.assertEqual(called_subcommands, [("item", "list"), ("item", "list")])

    def test_returns_empty_list_and_keeps_cache_when_all_vaults_are_empty(self):
        cache_path = self._with_cached_vaults([{"id": "v1", "name": "Personal"}, {"id": "v2", "name": "Work"}])
        with patch.object(pass_core, "_cli_run", return_value=_cp(stdout='{"items": []}')):
            result = pass_core.search("")
        self.assertEqual(result, [])
        self.assertTrue(os.path.exists(cache_path))

    def test_returns_partial_results_and_keeps_cache_when_one_vault_fails(self):
        cache_path = self._with_cached_vaults([{"id": "v1", "name": "Personal"}, {"id": "v2", "name": "Work"}])
        personal = [pass_core._parse_entry(item, "Personal") for item in self._items()["Personal"]]
        entries_by_vault = {"Personal": personal, "Work": None}
        with patch.object(pass_core, "_fetch_vault_items", side_effect=lambda vault: entries_by_vault[vault[1]]):
            result = pass_core.search("")
        self.assertEqual([e["name"] for e in result], ["GitHub"])
        self.assertTrue(os.path.exists(cache_path))

    def test_returns_empty_list_when_one_vault_is_empty_and_another_fails(self):
        cache_path = self._with_cached_vaults([{"id": "v1", "name": "Personal"}, {"id": "v2", "name": "Work"}])
        entries_by_vault = {"Personal": [], "Work": None}
        with patch.object(pass_core, "_fetch_vault_items", side_effect=lambda vault: entries_by_vault[vault[1]]):
            result = pass_core.search("")
        self.assertEqual(result, [])
        self.assertTrue(os.path.exists(cache_path))


class FetchMissingIconsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        patcher = patch.object(pass_core, "ICON_CACHE", self._tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_limits_downloads_per_run_and_deduplicates(self):
        domains = [f"site{i}.example" for i in range(5)] + ["site0.example"]
        with patch.object(pass_core.subprocess, "Popen") as popen:
            pass_core.fetch_missing_icons(domains, limit=3)
        popen.assert_called_once()
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[4:], ["site0.example", "site1.example", "site2.example"])

    def test_skips_cached_icons_before_applying_limit(self):
        with open(os.path.join(self._tmp.name, "cached.example.png"), "wb") as f:
            f.write(b"png")
        domains = ["cached.example", "first.example", "second.example", "third.example"]
        with patch.object(pass_core.subprocess, "Popen") as popen:
            pass_core.fetch_missing_icons(domains, limit=2)
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[4:], ["first.example", "second.example"])

    def test_does_not_spawn_when_limit_is_zero(self):
        with patch.object(pass_core.subprocess, "Popen") as popen:
            pass_core.fetch_missing_icons(["example.com"], limit=0)
        popen.assert_not_called()


class CliRunTests(unittest.TestCase):
    def test_uses_default_cli_timeout(self):
        with (
            patch.object(pass_core, "_CLI", "/usr/bin/pass-cli"),
            patch.object(pass_core.subprocess, "run", return_value=_cp()) as m,
        ):
            pass_core._cli_run("vault", "list")
        self.assertEqual(m.call_args.kwargs["timeout"], pass_core._CLI_TIMEOUT)

    def test_forwards_custom_timeout(self):
        with (
            patch.object(pass_core, "_CLI", "/usr/bin/pass-cli"),
            patch.object(pass_core.subprocess, "run", return_value=_cp()) as m,
        ):
            pass_core._cli_run("login", timeout=180)
        self.assertEqual(m.call_args.kwargs["timeout"], 180)

    def test_returns_timeout_error_result_on_timeout_expired(self):
        err = subprocess.TimeoutExpired(cmd=["pass-cli", "login"], timeout=180)
        with (
            patch.object(pass_core, "_CLI", "/usr/bin/pass-cli"),
            patch.object(pass_core.subprocess, "run", side_effect=err),
        ):
            result = pass_core._cli_run("login", timeout=180)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "timeout")


class UnlockTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._cache_path = os.path.join(self._tmp.name, "vaults.json")
        patcher = patch.object(pass_core, "_VAULT_CACHE", self._cache_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_uses_login_timeout_and_clears_existing_vault_cache(self):
        with open(self._cache_path, "w") as f:
            json.dump([{"name": "Stale"}], f)
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=0)) as m:
            self.assertTrue(pass_core.unlock())
        m.assert_called_once_with("login", timeout=pass_core._LOGIN_TIMEOUT)
        self.assertFalse(os.path.exists(self._cache_path))

    def test_succeeds_when_vault_cache_does_not_exist(self):
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=0)):
            self.assertTrue(pass_core.unlock())
        self.assertFalse(os.path.exists(self._cache_path))

    def test_keeps_vault_cache_when_login_fails(self):
        with open(self._cache_path, "w") as f:
            json.dump([{"name": "Existing"}], f)
        with patch.object(pass_core, "_cli_run", return_value=_cp(returncode=1, stderr="failed")) as m:
            self.assertFalse(pass_core.unlock())
        m.assert_called_once_with("login", timeout=pass_core._LOGIN_TIMEOUT)
        self.assertTrue(os.path.exists(self._cache_path))


if __name__ == "__main__":
    unittest.main()

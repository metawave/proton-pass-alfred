import os
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pass_core

_REQUIRE_VARIABLE = "REQUIRE_PASS_CLI"
_HELP_TIMEOUT = 30
_FLAGS_WITH_FIXED_VALUES = ("--output", "--filter-type", "--filter-state")
_COMPOSITE_ID = "SHARE_ID:ITEM_ID"


def _record_cli_calls_of_workflow():
    calls = []

    def record(*args, **_kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, returncode=0, stdout="{}", stderr="")

    with tempfile.TemporaryDirectory() as cache_dir, \
            patch.object(pass_core, "_cli_run", side_effect=record), \
            patch.object(pass_core, "_CACHE_DIR", cache_dir), \
            patch.object(pass_core, "_VAULT_CACHE", os.path.join(cache_dir, "vaults.json")):
        pass_core.unlock()
        pass_core.is_logged_in()
        pass_core._fetch_vault_items(("SHARE_ID", "Personal"))
        pass_core._fetch_vault_items((None, "Personal"))
        pass_core.get_password(_COMPOSITE_ID)
        pass_core.get_totp(_COMPOSITE_ID)
        pass_core.lock()
    return calls


def _split_command_and_flags(args):
    leading = []
    for arg in args:
        if arg.startswith("-"):
            break
        leading.append(arg)
    flags = [a.split("=", 1)[0] for a in args if a.startswith("--")]
    values = {a: args[i + 1] for i, a in enumerate(args[:-1]) if a in _FLAGS_WITH_FIXED_VALUES}
    return leading, flags, values


def _documented_command(help_text):
    usage = next(line for line in help_text.splitlines() if line.startswith("Usage:"))
    words = usage.split()[1:]
    end = next((i for i, w in enumerate(words) if w.startswith(("[", "<"))), len(words))
    return words[1:end], words[end:]


def _flag_description(help_text, flag):
    lines = help_text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.match(rf"\s+(-\w, )?{flag}(\s|=|$)", line)), None)
    if start is None:
        return None
    block = [lines[start]]
    for line in lines[start + 1:]:
        if re.match(r"\s+(-\w, )?--", line) or not line.strip():
            break
        block.append(line)
    return " ".join(block)


class PassCliSmokeTests(unittest.TestCase):
    """Checks the commands and flags the workflow uses against the installed pass-cli binary."""

    @classmethod
    def setUpClass(cls):
        if not pass_core._CLI:
            if os.environ.get(_REQUIRE_VARIABLE):
                raise AssertionError(f"pass-cli not found but {_REQUIRE_VARIABLE} is set")
            raise unittest.SkipTest("pass-cli is not installed")
        home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(home.cleanup)
        cls._env = {**os.environ, "HOME": home.name}

    def _run_cli(self, *args):
        return subprocess.run(
            [pass_core._CLI, *args],
            capture_output=True, text=True, timeout=_HELP_TIMEOUT, check=False, env=self._env,
        )

    def test_reports_a_version(self):
        result = self._run_cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout, r"\d+\.\d+\.\d+")

    def test_every_command_the_workflow_calls_still_exists(self):
        for args in _record_cli_calls_of_workflow():
            with self.subTest(command=" ".join(args[:3])):
                words, _, _ = _split_command_and_flags(args)
                result = self._run_cli(*words, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                documented, _ = _documented_command(result.stdout)
                self.assertTrue(documented, f"{' '.join(words)} is not a runnable command")
                self.assertEqual(documented, words[:len(documented)])

    def test_every_flag_the_workflow_passes_is_still_documented(self):
        for args in _record_cli_calls_of_workflow():
            words, flags, _ = _split_command_and_flags(args)
            help_text = self._run_cli(*words, "--help").stdout
            for flag in flags:
                with self.subTest(command=" ".join(words), flag=flag):
                    self.assertIsNotNone(_flag_description(help_text, flag), f"{flag} missing in help")

    def test_values_of_enumerated_flags_are_still_accepted(self):
        for args in _record_cli_calls_of_workflow():
            words, _, values = _split_command_and_flags(args)
            help_text = self._run_cli(*words, "--help").stdout
            for flag, value in values.items():
                with self.subTest(command=" ".join(words), flag=flag, value=value):
                    description = _flag_description(help_text, flag)
                    self.assertRegex(description, rf"\b{re.escape(value)}\b")


if __name__ == "__main__":
    unittest.main()

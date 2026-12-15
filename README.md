<p align="center">
  <img src="icon.png" width="128" height="128" alt="Proton Pass for Alfred">
</p>

<h1 align="center">Proton Pass for Alfred</h1>

<p align="center">
  Search and copy credentials from your <a href="https://proton.me/pass">Proton Pass</a> vaults using Alfred.
</p>

<p align="center">
  <a href="https://github.com/metawave/proton-pass-alfred/actions/workflows/ci.yml"><img src="https://github.com/metawave/proton-pass-alfred/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
</p>

<p align="center">
  <img src="screenshot.png" width="600" alt="Screenshot">
</p>

## Requirements

- [Alfred Powerpack](https://www.alfredapp.com/powerpack/)
- [pass-cli](https://protonpass.github.io/pass-cli/) — `brew install protonpass/tap/pass-cli`
- Python 3 (macOS built-in)

Optional: `brew install terminal-notifier` for richer notifications.

## Installation

Download the `.alfredworkflow` from [Releases](../../releases) and double-click to import.

## Usage

Type `pp` (or your configured keyword) to search your vault. On first use you'll be prompted to log in via browser.

| Shortcut | Action |
|----------|--------|
| `Enter` | Copy password (clears after the clipboard timeout)* |
| `Cmd+Enter` | Copy username |
| `Alt+Enter` | Copy TOTP (clears after the clipboard timeout) |
| `Shift+Enter` | Open URL |

*Copying secrets takes 1-2s as they are fetched on demand from pass-cli and never cached.

All vaults are searched simultaneously. You can optionally assign a hotkey in Alfred's workflow settings.

## Configuration

Open the workflow in Alfred Preferences and click *Configure Workflow…*. Your settings survive workflow updates.

| Setting | Default | Description |
|---------|---------|-------------|
| Keyword | `pp` | Keyword to search your vault |
| Clipboard timeout | `30` | Seconds until copied passwords and TOTP codes are cleared; `0` never clears them. Invalid values fall back to 30. |
| Favicons | on | Fetches website icons from `icons.bitwarden.net`. Turn off to avoid this network request; already cached icons are still shown. |

## Compatibility with pass-cli

`pass-cli` changes often, so a scheduled GitHub Actions workflow
([pass-cli compatibility](.github/workflows/cli-compat.yml)) checks the latest release every day:

1. It reads the newest version from `https://proton.me/download/pass-cli/versions.json`,
   downloads the binary and verifies its checksum.
2. It runs the tests against it:
   - Contract tests feed real `pass-cli` output (`tests/fixtures`) through the workflow's parsing code.
   - Smoke tests check that every command and flag the workflow uses still exists in the installed `pass-cli`.
   - Integration tests log in with a personal access token and run the workflow's functions against a dummy vault in a Proton Pass test account.
3. If a scheduled run fails, it opens an issue that names the `pass-cli` version.

The integration tests need the repository secret `PROTON_PASS_TEST_TOKEN`, a
[personal access token](https://protonpass.github.io/pass-cli/commands/personal-access-token/) with viewer access to the
vault `alfred-ci` (see `tests/fixtures/README.md`). They are mandatory in CI and are only skipped on pull requests from forks
and when run locally without the token.

Run the tests locally with `python3 -m unittest discover -s tests -t .`.

## Privacy & Security

- **No secrets on disk** — only vault names and website favicons are cached
- **No shell execution** — all external commands use safe argument lists
- **Clipboard auto-clear** — passwords and TOTP codes are removed after 30s (configurable)
- **No network calls** except to `pass-cli` and a public favicon CDN (can be turned off)

## Disclaimer

This is an unofficial, community-maintained project and is not affiliated with, endorsed by, or associated with Proton AG. Proton and Proton Pass are trademarks of Proton AG.

## License

[MIT](LICENSE)

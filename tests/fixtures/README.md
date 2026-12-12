# pass-cli output fixtures

Hand-written samples of the `pass-cli` JSON output the workflow parses.
They contain every field `pass_core.py` reads, with made-up values.

When the real output changes, capture it (`pass-cli vault list --output json`,
`pass-cli item list <vault> --filter-type login --output json --show-secrets`,
`pass-cli item totp ... --output json`), replace names, URLs and secrets, and
update the fixture here.

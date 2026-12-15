# pass-cli output fixtures

Real `pass-cli` 2.8.1 output of the dummy vault `alfred-ci` in the Proton Pass test account
`metawave-pass-ci`, read with a personal access token. It holds only dummy data.
`test_cli_integration.py` compares the structure of the live output with these files, so they
show when the CLI output changes.

| File | Command |
|------|---------|
| `vault_list.json` | `pass-cli vault list --output json` |
| `item_list_alfred_ci.json` | `pass-cli item list alfred-ci --filter-type login --output json --show-secrets` |
| `item_totp.json` | `pass-cli item totp --share-id=… --item-id=… --output json` for "Example TOTP" |
| `item_totp_multiple.json` | same for "Two TOTPs" (a second TOTP as custom field) |
| `item_password.txt` | `pass-cli item view --field password --share-id=… --item-id=…` for "GitHub" |

## Recreating the test vault

```
pass-cli vault create --name alfred-ci
pass-cli item create login --vault-name alfred-ci --title GitHub --username alice --password dummy-password-1 --url https://github.com/login --url https://github.com
pass-cli item create login --vault-name alfred-ci --title Mail --email alice@example.org --password dummy-password-2
echo '{"title":"Example TOTP","username":"bob","email":null,"password":"dummy-password-3","totp_uri":"otpauth://totp/Example:bob?secret=JBSWY3DPEHPK3PXP&issuer=Example","urls":["https://example.com"],"extra_fields":[]}' | pass-cli item create login --vault-name alfred-ci --from-template -
echo '{"title":"Two TOTPs","username":"carol","email":null,"password":"dummy-password-4","totp_uri":"otpauth://totp/Multi:carol?secret=JBSWY3DPEHPK3PXP&issuer=Multi","urls":["https://multi.example.com"],"extra_fields":[{"kind":"totp","title":"Admin 2FA","value":"otpauth://totp/Multi:admin?secret=GEZDGNBVGY3TQOJQ&issuer=Multi"}]}' | pass-cli item create login --vault-name alfred-ci --from-template -
echo '{"title":"Server notes","note":"Dummy note"}' | pass-cli item create note --vault-name alfred-ci --from-template -
pass-cli pat create --name alfred-ci --expiration 1y
pass-cli pat access grant --personal-access-token-name alfred-ci --vault-name alfred-ci --role viewer
```

The token goes into the repository secret `PROTON_PASS_TEST_TOKEN`.

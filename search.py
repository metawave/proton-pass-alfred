import json
import sys


def alfred_json(items):
    print(json.dumps({"items": items}))


def make_item(uid, title, subtitle, arg, variables=None, mods=None, match=None):
    item = {"uid": uid, "title": title, "subtitle": subtitle, "arg": arg}
    if variables:
        item["variables"] = variables
    if mods:
        item["mods"] = mods
    if match:
        item["match"] = match
    return item


LOGIN_ITEM = make_item(
    "unlock", "Log in to Proton Pass",
    "Press Enter to log in via browser", "__unlock__",
    variables={"action": "__unlock__"},
)

LOGOUT_ITEM = make_item(
    "lock", "Log out",
    "Log out from Proton Pass", "__lock__",
    variables={"action": "lock"},
    match="log out logout lock",
)

try:
    from pass_core import (
        favicons_enabled,
        fetch_missing_icons,
        icon_path,
        search,
        validate,
    )
    validate()
except RuntimeError:
    import traceback
    _err = traceback.format_exc().splitlines()[-1]
    alfred_json([make_item("error", "Setup required", _err, "")])
    sys.exit(0)


def _entry_to_item(entry):
    uid = entry["id"]
    name = entry["name"]
    username = entry["username"]
    url = entry.get("url", "")
    domain = entry.get("domain")
    vault = entry.get("vault", "")

    sub = username or "(no username)"
    if domain:
        sub = f"{sub} – {domain}"
    if vault:
        sub = f"{sub} [{vault}]"

    base_vars = {"item_id": uid, "item_user": username}
    mods = {
        "cmd": {
            "subtitle": f"Copy username: {username}" if username else "No username",
            "variables": {**base_vars, "action": "username"},
        },
        "alt": {
            "subtitle": "Copy TOTP code",
            "variables": {**base_vars, "action": "totp"},
        },
    }
    if url:
        mods["shift"] = {
            "subtitle": f"Open {url}",
            "variables": {**base_vars, "action": "open_url", "item_url": url},
        }
    else:
        mods["shift"] = {"subtitle": "No URL available", "valid": False}

    item = make_item(
        uid, name, sub, uid,
        variables={**base_vars, "action": "password"},
        mods=mods,
        match=entry.get("match"),
    )

    cached = icon_path(domain)
    if cached:
        item["icon"] = {"type": "", "path": cached}

    return item


def run():
    entries = search("")

    if entries is None:
        alfred_json([LOGIN_ITEM])
        return

    items = [_entry_to_item(entry) for entry in entries]
    items.append(LOGOUT_ITEM)
    domains = [entry["domain"] for entry in entries if entry.get("domain")]

    alfred_json(items)
    if favicons_enabled():
        fetch_missing_icons(domains)


if __name__ == "__main__":
    run()

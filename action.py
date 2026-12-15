import os
import sys

from pass_core import (
    clipboard_set,
    clipboard_timeout,
    get_password,
    get_totp,
    lock,
    notify,
    open_url,
    unlock,
    validate,
)


def copied_message(what, clear_after):
    if clear_after > 0:
        return f"{what} copied (clears in {clear_after}s)"
    return f"{what} copied"


def copy_secret(secret, what):
    clear_after = clipboard_timeout()
    clipboard_set(secret, clear_after=clear_after)
    notify(copied_message(what, clear_after))


def run():
    action = os.environ.get("action", "")
    item_id = os.environ.get("item_id", "")
    item_user = os.environ.get("item_user", "")

    if action == "__unlock__":
        notify("Logged in" if unlock() else "Login failed")
        return

    if action == "lock":
        lock()
        notify("Logged out")
        return

    if not item_id:
        notify("No item selected")
        return

    if action == "password":
        pw = get_password(item_id)
        if pw:
            copy_secret(pw, "Password")
        else:
            notify("Could not get password")

    elif action == "username":
        if item_user:
            clipboard_set(item_user)
            notify("Username copied")
        else:
            notify("No username available")

    elif action == "totp":
        code = get_totp(item_id)
        if code:
            copy_secret(code, "TOTP")
        else:
            notify("Could not get TOTP")

    elif action == "open_url":
        url = os.environ.get("item_url", "")
        if not open_url(url):
            notify("Blocked: only http/https URLs" if url else "No URL available")

    else:
        notify(f"Unknown action: {action}")


if __name__ == "__main__":
    try:
        validate()
    except RuntimeError as e:
        notify(str(e))
        sys.exit(1)
    run()

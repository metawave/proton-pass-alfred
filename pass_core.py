import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

_CLI_TIMEOUT = 15
_LOGIN_TIMEOUT = 180
_CACHE_DIR = os.path.expanduser("~/.cache/proton-pass-alfred")
ICON_CACHE = os.path.join(_CACHE_DIR, "icons")
_VAULT_CACHE = os.path.join(_CACHE_DIR, "vaults.json")
_VAULT_CACHE_TTL = 300
_SAFE_DOMAIN = re.compile(r'^[a-zA-Z0-9]([a-zA-Z0-9\-.]{0,251}[a-zA-Z0-9])?$')
_WORKFLOW_DIR = os.path.dirname(os.path.abspath(__file__))
_NOTIFIER = shutil.which("terminal-notifier")
DEFAULT_CLIPBOARD_TIMEOUT = 30
MAX_ICON_DOWNLOADS = 20


def clipboard_timeout():
    """Seconds until copied secrets are cleared, set in the workflow configuration; 0 keeps them."""
    try:
        seconds = int(os.environ.get("clipboard_timeout", ""))
    except ValueError:
        return DEFAULT_CLIPBOARD_TIMEOUT
    return seconds if seconds >= 0 else DEFAULT_CLIPBOARD_TIMEOUT


def favicons_enabled():
    return os.environ.get("load_favicons", "1") != "0"


def _resolve_cli():
    cli = shutil.which("pass-cli")
    if cli:
        return cli
    fallback = os.path.expanduser("~/.local/bin/pass-cli")
    if os.path.isfile(fallback) and os.access(fallback, os.X_OK):
        return fallback
    return None


_CLI = _resolve_cli()


def validate():
    if not _CLI:
        raise RuntimeError("pass-cli not found. Install via: brew install protonpass/tap/pass-cli")


def _cli_run(*args, timeout=_CLI_TIMEOUT):
    try:
        return subprocess.run(
            [_CLI] + list(args),
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, returncode=1, stdout="", stderr="timeout")


def _cli_secret(composite_id, *args):
    share_id, _, item_id = composite_id.partition(":")
    if not share_id or not item_id:
        return None
    r = _cli_run(*args, f"--share-id={share_id}", f"--item-id={item_id}")
    return r.stdout.removesuffix("\r\n").removesuffix("\n") if r.returncode == 0 else None


def _clear_vault_cache():
    try:
        os.remove(_VAULT_CACHE)
    except OSError:
        pass


def unlock():
    if _cli_run("login", timeout=_LOGIN_TIMEOUT).returncode != 0:
        return False
    _clear_vault_cache()
    return True


def lock():
    _clear_vault_cache()
    _cli_run("logout")


def is_logged_in():
    return _list_vaults() is not None


def _list_vaults():
    os.makedirs(_CACHE_DIR, exist_ok=True)
    try:
        if time.time() - os.stat(_VAULT_CACHE).st_mtime < _VAULT_CACHE_TTL:
            with open(_VAULT_CACHE) as f:
                return json.load(f)
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    r = _cli_run("vault", "list", "--output", "json")
    if r.returncode != 0:
        return None
    try:
        vaults = json.loads(r.stdout).get("vaults", [])
    except (json.JSONDecodeError, ValueError):
        return None
    try:
        with open(_VAULT_CACHE, "w") as f:
            json.dump(vaults, f)
    except OSError:
        pass
    return vaults


def _extract_domain(uris):
    for uri in (uris or []):
        try:
            host = urlparse(uri).hostname
            if host and _SAFE_DOMAIN.match(host):
                return host
        except ValueError:
            continue
    return None


def _build_match(*parts):
    seen = set()
    tokens = []
    for part in parts:
        if part and part not in seen:
            seen.add(part)
            tokens.append(part)
    return " ".join(tokens)


def _parse_entry(entry, vault_name):
    content = entry.get("content", {})
    login = content.get("content", {}).get("Login", {})
    item_id = entry.get("id")
    share_id = entry.get("share_id")
    state = entry.get("state")
    if not item_id or not share_id or (state and state != "Active"):
        return None
    title = content.get("title") or ""
    email = login.get("email") or ""
    username = login.get("username") or email
    urls = [u for u in (login.get("urls") or []) if u]
    return {
        "id": f"{share_id}:{item_id}",
        "name": title,
        "username": username,
        "email": email,
        "url": urls[0] if urls else "",
        "urls": urls,
        "domain": _extract_domain(urls),
        "vault": vault_name,
        "match": _build_match(title, username, email, *urls, vault_name),
    }


def _matches_query(entry, terms):
    haystack = entry["match"].lower()
    return all(term in haystack for term in terms)


def _fetch_vault_items(vault):
    # pass-cli omits username, email, and urls without --show-secrets;
    # parse immediately so password, totp_uri, and other secrets are discarded right away.
    share_id, vault_name = vault
    # Vault names are not unique, so address the vault by share_id when it is known.
    selector = f"--share-id={share_id}" if share_id else vault_name
    r = _cli_run(
        "item", "list", selector,
        "--filter-type", "login", "--filter-state", "active",
        "--output", "json", "--show-secrets",
    )
    if r.returncode != 0:
        return None
    try:
        data = json.loads(r.stdout)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    raw_items = data.get("items", [])
    if not isinstance(raw_items, list):
        return None
    entries = []
    for item in raw_items:
        parsed = _parse_entry(item, vault_name)
        if parsed:
            entries.append(parsed)
    return entries


def search(query=""):
    vaults = _list_vaults()
    if vaults is None:
        return None
    vault_refs = [(v.get("share_id"), v["name"]) for v in vaults if v.get("name")]
    if not vault_refs:
        return []
    terms = query.lower().split()
    results = []
    any_succeeded = False
    with ThreadPoolExecutor(max_workers=min(len(vault_refs), 8)) as pool:
        for entries in pool.map(_fetch_vault_items, vault_refs):
            if entries is None:
                continue
            any_succeeded = True
            for entry in entries:
                if terms and not _matches_query(entry, terms):
                    continue
                results.append(entry)
    if not any_succeeded:
        _clear_vault_cache()
        return None
    return results


def get_password(composite_id):
    return _cli_secret(composite_id, "item", "view", "--field", "password")


def get_totp(composite_id):
    share_id, _, item_id = composite_id.partition(":")
    if not share_id or not item_id:
        return None
    r = _cli_run("item", "totp", f"--share-id={share_id}", f"--item-id={item_id}", "--output", "json")
    if r.returncode != 0:
        return None
    try:
        data = json.loads(r.stdout)
    except (json.JSONDecodeError, ValueError):
        return None
    code = data.get("totp")
    if not code and data:
        code = next(iter(data.values()), None)
    return code or None


def open_url(url):
    if url and urlparse(url).scheme in {"http", "https"}:
        subprocess.run(["open", url], check=False)
        return True
    return False


def icon_path(domain):
    if not domain:
        return None
    p = os.path.join(ICON_CACHE, f"{domain}.png")
    return p if os.path.isfile(p) else None


def fetch_missing_icons(domains, limit=MAX_ICON_DOWNLOADS):
    missing = [
        d for d in dict.fromkeys(domains)
        if d and not os.path.isfile(os.path.join(ICON_CACHE, f"{d}.png"))
    ][:max(limit, 0)]
    if not missing:
        return
    os.makedirs(ICON_CACHE, exist_ok=True)
    script = (
        "import os, sys, urllib.request\n"
        "cache = sys.argv[1]\n"
        "for d in sys.argv[2:]:\n"
        "    p = os.path.join(cache, d + '.png')\n"
        "    if os.path.exists(p):\n"
        "        continue\n"
        "    try:\n"
        "        req = urllib.request.Request(f'https://icons.bitwarden.net/{d}/icon.png',\n"
        "            headers={'User-Agent': 'proton-pass-alfred/1.0'})\n"
        "        resp = urllib.request.urlopen(req, timeout=5)\n"
        "        data = resp.read(262145)\n"
        "        if 501 <= len(data) <= 262144:\n"
        "            with open(p, 'wb') as f:\n"
        "                f.write(data)\n"
        "    except Exception:\n"
        "        pass\n"
    )
    subprocess.Popen(
        [sys.executable, "-c", script, ICON_CACHE] + missing,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
    )


def clipboard_set(text, clear_after=0):
    subprocess.run(["pbcopy"], input=text, text=True, check=True)
    if clear_after > 0:
        digest = hashlib.sha256(text.encode()).hexdigest()
        script = (
            "import subprocess, time, sys, hashlib, os\n"
            "time.sleep(int(sys.argv[1]))\n"
            "digest = sys.stdin.read().strip()\n"
            "r = subprocess.run(['pbpaste'], capture_output=True, text=True)\n"
            "if hashlib.sha256(r.stdout.encode()).hexdigest() == digest:\n"
            "    subprocess.run(['pbcopy'], input='', text=True)\n"
            "    notifier = sys.argv[2] if len(sys.argv) > 2 else ''\n"
            "    msg = 'Clipboard cleared'\n"
            "    title = 'Proton Pass'\n"
            "    if notifier:\n"
            "        icon = sys.argv[3] if len(sys.argv) > 3 else ''\n"
            "        subprocess.run([notifier, '-title', title, '-message', msg,\n"
            "            '-contentImage', icon, '-group', 'proton-pass-alfred',\n"
            "            '-sender', 'com.runningwithcrayons.Alfred'], capture_output=True)\n"
            "    else:\n"
            "        subprocess.run(['osascript', '-e',\n"
            "            'on run argv\\n  display notification (item 1 of argv) with title (item 2 of argv)\\nend run',\n"
            "            msg, title], capture_output=True)\n"
        )
        args = [sys.executable, "-c", script, str(clear_after)]
        if _NOTIFIER:
            args += [_NOTIFIER, os.path.join(_WORKFLOW_DIR, "icon.png")]
        proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True, text=True,
        )
        proc.stdin.write(digest)
        proc.stdin.close()


def notify(message, title="Proton Pass"):
    if _NOTIFIER:
        icon = os.path.join(_WORKFLOW_DIR, "icon.png")
        subprocess.run(
            [_NOTIFIER, "-title", title, "-message", message,
             "-contentImage", icon, "-group", "proton-pass-alfred",
             "-sender", "com.runningwithcrayons.Alfred"],
            capture_output=True, check=False,
        )
    else:
        script = (
            "on run argv\n"
            "  display notification (item 1 of argv) with title (item 2 of argv)\n"
            "end run"
        )
        subprocess.run(["osascript", "-e", script, message, title], capture_output=True, check=False)

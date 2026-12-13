"""
The Browser App's relay: the Gateway's end of the connection OpenClaw's Chrome extension dials.

OpenClaw's extension (openclaw/extensions/browser/chrome-extension) works on tabs of the
person's own signed-in Chrome through chrome.debugger. It holds no tools. It dials a
Gateway at wss://<host>/browser/extension, proves it holds the pairing key (Browser Relay
Authentication v2, modules/relay-auth-v2.js), lists the tabs it may share, and then takes
commands: attach, detach, cdp, createTab, closeTab, activateTab
(modules/relay-command-handler.js). In OpenClaw the Gateway hands those to Playwright.
Here the board is the Gateway, and tabs.py sends the page commands itself.

The path is a route on the board's WebSocket server (wsserver.route). Its frames reach
_on_event from the board's queue pump, so everything here runs on the interpreter's own
thread, between the awaits of whoever is waiting for an answer. main.py opens the path once
the server is up, and keeps the connection (keep()).

The pairing key is 64 hex characters, made on the board and kept in /settings/browser.json,
apart from the App's files, so an update keeps it. The string the person pastes into the extension (Settings, Advanced manual pairing) is
wss://<name>.local/browser/extension#<key>, and is a password. The name is the one on the
board's certificate, and Chrome has to trust that certificate itself (imported in its
certificate manager): Chrome gives an extension no way past a certificate warning.
"""

import asyncio
import binascii
import hashlib
import json
import os
import time

from lib.sys.log import log

PATH = "/browser/extension"
PROTOCOL = "openclaw-extension-relay.v2"
STORE = "/settings/browser.json"

_LABEL = "openclaw.browser-relay.auth"
_VERSION = 2
_CHALLENGE_MS = 10000   # relay-auth-v2.js CHALLENGE_LIFETIME_MS: how long a challenge may last
_UNPROVEN_MS = 10000    # a client that hasn't proved the key by then loses its place
_PING_S = 20            # relay-bridge.ts: a frame this often keeps the extension's worker awake
COMMAND_MS = 20000

# What a proof covers, in relay-auth-v2-crypto.js's order
_FIELDS = ("keyId", "instanceId", "sessionId", "clientNonce", "serverNonce", "issuedAtMs",
           "expiresAtMs", "role", "transport", "method", "resource", "flow")

_UNIX = 946684800 if time.gmtime(0)[0] == 2000 else 0


class RelayError(Exception):
    pass


# ---------------------------------------------------------------------------
# Browser Relay Authentication v2, the Gateway's side
# ---------------------------------------------------------------------------

def _b64u(data):
    return binascii.b2a_base64(data).decode().rstrip("\n=").replace("+", "-").replace("/", "_")


def _is_b64u(value, length):
    if not isinstance(value, str) or len(value) != length:
        return False
    for ch in value:
        if not (ch.isalpha() or ch.isdigit() or ch in "-_"):
            return False
    return True


def _hmac(key, message):
    key = key + bytes(64 - len(key))
    inner = hashlib.sha256(bytes(b ^ 0x36 for b in key))
    inner.update(message)
    outer = hashlib.sha256(bytes(b ^ 0x5C for b in key))
    outer.update(inner.digest())
    return outer.digest()


def _same(a, b):
    """Compare two proofs without stopping at the first difference."""
    if len(a) != len(b):
        return False
    diff = 0
    for x, y in zip(a, b):
        diff |= ord(x) ^ ord(y)
    return diff == 0


def key_id(key):
    """deriveRelayAuthKeyId: what a pairing key is called on the wire."""
    return _b64u(hashlib.sha256(key).digest())[:22]


def proof(key, kind, fields, client_proof=None):
    """computeRelayAuthProof. The bytes signed are JSON.stringify of a list, which for these
    values (base64url, plain words and whole numbers) is the values joined with commas."""
    parts = ['"%s"' % _LABEL, str(_VERSION), '"%s"' % kind]
    for name in _FIELDS:
        value = fields[name]
        parts.append(str(value) if isinstance(value, int) else '"%s"' % value)
    if client_proof is not None:
        parts.append('"%s"' % client_proof)
    return _b64u(_hmac(key, ("[" + ",".join(parts) + "]").encode()))


def challenge(key, instance, client_nonce, now_ms, session=None, server_nonce=None):
    """The fields of an auth.challenge for a client's hello."""
    return {
        "keyId": key_id(key),
        "instanceId": instance,
        "sessionId": session or _b64u(os.urandom(16)),
        "clientNonce": client_nonce,
        "serverNonce": server_nonce or _b64u(os.urandom(32)),
        "issuedAtMs": now_ms,
        "expiresAtMs": now_ms + _CHALLENGE_MS,
        "role": "extension",
        "transport": "websocket",
        "method": "GET",
        "resource": PATH,
        "flow": "extension",
    }


def _now_ms():
    """Unix time, which the extension checks a challenge against (30 s either way)."""
    return (int(time.time()) + _UNIX) * 1000


# ---------------------------------------------------------------------------
# The pairing key
# ---------------------------------------------------------------------------

def _read():
    try:
        with open(STORE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _write(stored):
    with open(STORE, "w") as f:
        json.dump(stored, f)


def key():
    """The pairing key as bytes, or None where the board has made none."""
    value = _read().get("key")
    if isinstance(value, str) and len(value) == 64:
        try:
            return binascii.unhexlify(value)
        except ValueError:
            pass
    return None


def own_name():
    """The name on the board's certificate, which is the only one a browser takes it by."""
    import network
    name = network.hostname()
    return name if name.endswith(".local") else name + ".local"


def certificate():
    """The board's own certificate, as PEM. An extension can't use the exception a person
    gives Chrome on its warning page, so Chrome has to trust this once."""
    try:
        from lib.sys import settings
        path = settings.get("server.https_cert_file", "/certs/servercert.pem")
    except ImportError:
        path = "/certs/servercert.pem"
    with open(path) as f:
        return f.read()


def routable():
    """Whether the board's firmware can open a second WebSocket path (pyDirect's
    wsserver.route, in firmware built from pyDirect master dc1742c5 on)."""
    import wsserver
    return hasattr(wsserver, "route")


def pairing(host=None):
    """The string to paste into the extension: the board by the name on its certificate
    (or `host`), the path and the key. Makes the key the first time."""
    if not routable():
        raise RelayError("This board's firmware has no path for a browser to dial: it needs an update")
    host = host or own_name()
    stored = _read()
    if not (isinstance(stored.get("key"), str) and len(stored["key"]) == 64):
        stored["key"] = binascii.hexlify(os.urandom(32)).decode()
        _write(stored)
    start()
    return "wss://%s%s#%s" % (host, PATH, stored["key"])


def forget():
    """Drop the key, and the browser with it."""
    stored = _read()
    if stored.pop("key", None) is not None:
        _write(stored)
    if _state["active"] is not None:
        _close(_state["active"])


# ---------------------------------------------------------------------------
# The connection
# ---------------------------------------------------------------------------

_state = {
    "routed": False,    # the path is open
    "instance": _b64u(os.urandom(16)),   # this run's instanceId
    "clients": {},      # WebSocket client -> {"since": ticks, "auth": challenge fields or None}
    "active": None,     # the client that proved the key
    "browser": {},      # what its hello said
    "tabs": [],         # the tabs it shares: {"tabId", "url", "title", "active"}
    "attached": {},     # tabId -> targetId, for tabs the debugger is on
    "pending": {},      # seq -> [Event, reply]
    "seq": 0,
    "listeners": [],    # called with (tabId, reason) when a tab's debugger goes
}


def _send(client, message):
    import wsserver
    return wsserver.send(client, json.dumps(message, separators=(",", ":")))


def _close(client):
    import wsserver
    _state["clients"].pop(client, None)
    if client == _state["active"]:
        _lost()
    wsserver.close(client)


def _lost():
    """The browser has gone: whoever waits for an answer gets none."""
    _state["active"] = None
    _state["tabs"] = []
    _state["browser"] = {}
    gone = list(_state["attached"])
    _state["attached"] = {}
    for slot in _state["pending"].values():
        slot[0].set()
    for tab in gone:
        _tell(tab, "disconnected")


def _tell(tab, reason):
    for listener in _state["listeners"]:
        try:
            listener(tab, reason)
        except Exception as e:
            log("warning", "browser relay: listener failed: %s" % e, source="browser")


def _on_event(client, event, payload):
    import wsserver
    clients = _state["clients"]
    if event == wsserver.CONNECT:
        clients[client] = {"since": time.ticks_ms(), "auth": None}
        return
    if event == wsserver.DISCONNECT:
        clients.pop(client, None)
        if client == _state["active"]:
            log("info", "browser relay: the browser disconnected", source="browser")
            _lost()
        return
    conn = clients.get(client)
    if conn is None:
        return
    message = None
    if isinstance(payload, str):
        try:
            message = json.loads(payload)
        except ValueError:
            pass
    if not isinstance(message, dict):
        if client != _state["active"]:
            _close(client)
        return
    if client == _state["active"]:
        _frame(client, message)
    else:
        _prove(client, conn, message)


def _prove(client, conn, message):
    """hello -> challenge, response -> ok. Anything else, or out of turn, ends it."""
    k = key()
    kind = message.get("type")
    if k is not None and kind == "auth.hello" and conn["auth"] is None:
        nonce = message.get("clientNonce")
        if message.get("v") == _VERSION and message.get("keyId") == key_id(k) and _is_b64u(nonce, 43):
            fields = challenge(k, _state["instance"], nonce, _now_ms())
            conn["auth"] = fields
            out = {"type": "auth.challenge", "v": _VERSION}
            out.update(fields)
            out["serverProof"] = proof(k, "server", fields)
            _send(client, out)
            return
        log("warning", "browser relay: a client offered another key", source="browser")
    elif k is not None and kind == "auth.response" and conn["auth"] is not None:
        fields = conn["auth"]
        theirs = message.get("clientProof")
        if (message.get("v") == _VERSION and message.get("sessionId") == fields["sessionId"]
                and _now_ms() <= fields["expiresAtMs"] and isinstance(theirs, str)
                and _same(theirs, proof(k, "client", fields))):
            _send(client, {"type": "auth.ok", "v": _VERSION, "sessionId": fields["sessionId"],
                           "acceptProof": proof(k, "accept", fields, theirs)})
            old = _state["active"]
            if old is not None and old != client:
                _close(old)
            conn["auth"] = True
            _state["active"] = client
            log("info", "browser relay: a browser proved the key", source="browser")
            return
        log("warning", "browser relay: a client's proof was wrong", source="browser")
    _close(client)


def _frame(client, message):
    """A frame from the browser that proved the key."""
    kind = message.get("type")
    if kind in ("result", "error"):
        slot = _state["pending"].get(message.get("seq"))
        if slot is not None:
            slot[1] = message
            slot[0].set()
    elif kind == "hello":
        _state["browser"] = {"browser": message.get("browserVersion"),
                             "extension": message.get("extensionVersion")}
        _state["tabs"] = message.get("tabs") or []
    elif kind == "tabs":
        _state["tabs"] = message.get("tabs") or []
    elif kind == "detached":
        tab = message.get("tabId")
        if _state["attached"].pop(tab, None) is not None:
            _tell(tab, message.get("reason") or "detached")
    elif isinstance(kind, str) and kind.startswith("auth."):
        _close(client)


async def keep():
    """The App's work, from boot: open the path once the board's server is up and a key has
    been made, take away clients that haven't proved the key, and send the browser a frame
    every so often."""
    import wsserver
    if not routable():
        log("warning", "browser relay: this firmware has no wsserver.route, so no browser can pair",
            source="browser")
        return
    waited = 0
    while True:
        await asyncio.sleep(5)
        if not _state["routed"]:
            try:
                start()
            except RuntimeError:
                pass                # the board's web server isn't up yet
        now = time.ticks_ms()
        for client, conn in list(_state["clients"].items()):
            if client != _state["active"] and time.ticks_diff(now, conn["since"]) > _UNPROVEN_MS:
                _close(client)
        waited += 5
        if waited >= _PING_S:
            waited = 0
            active = _state["active"]
            if active is not None and not _send(active, {"type": "ping"}):
                if not wsserver.is_connected(active):
                    _state["clients"].pop(active, None)
                    _lost()


def start():
    """Open the path, where the board has a key to pair with. Safe to call again. Raises
    RuntimeError while the board's web server isn't up."""
    if key() is None:
        return False
    import wsserver
    wsserver.route(PATH, PROTOCOL, _on_event)
    if not _state["routed"]:
        _state["routed"] = True
        log("info", "browser relay: listening on %s" % PATH, source="browser")
    return True


def status():
    return {
        "routable": routable(),
        "paired": key() is not None,
        "connected": _state["active"] is not None,
        "browser": _state["browser"].get("browser"),
        "extension": _state["browser"].get("extension"),
        "tabs": len(_state["tabs"]),
    }


def tabs():
    return _state["tabs"]


def on_detach(listener):
    if listener not in _state["listeners"]:
        _state["listeners"].append(listener)


async def command(kind, timeout_ms=COMMAND_MS, **fields):
    """Send the extension one command and wait for its answer."""
    active = _state["active"]
    if active is None:
        raise RelayError("No browser is connected")
    _state["seq"] += 1
    seq = _state["seq"]
    slot = [asyncio.Event(), None]
    _state["pending"][seq] = slot
    fields["type"] = kind
    fields["seq"] = seq
    try:
        if not _send(active, fields):
            raise RelayError("The browser's connection dropped")
        try:
            await asyncio.wait_for_ms(slot[0].wait(), timeout_ms)
        except asyncio.TimeoutError:
            raise RelayError("The browser didn't answer within %d s" % (timeout_ms // 1000))
    finally:
        _state["pending"].pop(seq, None)
    reply = slot[1]
    if reply is None:
        raise RelayError("The browser's connection dropped")
    if reply.get("type") == "error":
        raise RelayError(reply.get("message") or "The browser refused")
    return reply.get("result") or {}


async def attach(tab):
    if tab not in _state["attached"]:
        result = await command("attach", tabId=tab)
        _state["attached"][tab] = result.get("targetId")
        return True
    return False


async def cdp(tab, method, params=None, timeout_ms=COMMAND_MS):
    """One Chrome DevTools Protocol command on a shared tab."""
    return await command("cdp", timeout_ms, tabId=tab, method=method, params=params or {})

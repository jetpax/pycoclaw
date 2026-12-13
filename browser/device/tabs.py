"""
The work of the Browser App's tools, on the tabs the person's own Chrome shares:
look() for browser_look, act() for browser_act.

OpenClaw's browser tool (extensions/browser/src/browser-tool*.ts) drives a browser through
Playwright in the Gateway. A board can't run Playwright, so this speaks the Chrome DevTools
Protocol itself, through OpenClaw's Chrome extension and relay.py, and has the page make its
own snapshot (page.py), cut to OpenClaw's compact limit. Looking and acting are two tools, so
that an agent's rule for tools that change things covers acting and not looking.

A snapshot's refs live in the page. After the page changes they are gone, and the next
act says so.
"""

import asyncio
import json

from lib.sys.log import log

from . import relay
from .page import JS

MAX_CHARS = 8000        # OpenClaw's DEFAULT_AI_SNAPSHOT_EFFICIENT_MAX_CHARS
_LOAD_MS = 15000
_WORLD = "pfc"

# tab -> the script world's context id in that tab's page
_worlds = {}
# tabs the debugger was set up on
_set_up = set()

# key -> (code, Windows virtual key, the text it types)
_KEYS = {
    "Enter": ("Enter", 13, "\r"), "Tab": ("Tab", 9, None), "Escape": ("Escape", 27, None),
    "Backspace": ("Backspace", 8, None), "Delete": ("Delete", 46, None),
    "ArrowUp": ("ArrowUp", 38, None), "ArrowDown": ("ArrowDown", 40, None),
    "ArrowLeft": ("ArrowLeft", 37, None), "ArrowRight": ("ArrowRight", 39, None),
    "Home": ("Home", 36, None), "End": ("End", 35, None),
    "PageUp": ("PageUp", 33, None), "PageDown": ("PageDown", 34, None),
    "Space": ("Space", 32, " "),
}
_MODIFIERS = {"Alt": 1, "Control": 2, "Ctrl": 2, "Meta": 4, "Cmd": 4, "Shift": 8}


class _Stale(Exception):
    """The page a script world belonged to has gone."""


def _forget(tab, reason=None):
    _worlds.pop(tab, None)
    _set_up.discard(tab)


relay.on_detach(_forget)


def _tab(args):
    """The tab an action is for: tab, else the one in front, else the only one."""
    tabs = relay.tabs()
    target = args.get("tab")
    if target is not None and str(target).strip():
        for t in tabs:
            if str(t.get("tabId")) == str(target).strip():
                return t["tabId"]
        raise relay.RelayError("No shared tab %s. browser_look tabs lists them." % target)
    if len(tabs) == 1:
        return tabs[0]["tabId"]
    front = [t for t in tabs if t.get("active")]
    if len(front) == 1:
        return front[0]["tabId"]
    if not tabs:
        raise relay.RelayError("The browser shares no tab")
    raise relay.RelayError("Several tabs are shared: give tab. browser_look tabs lists them.")


async def _attach(tab):
    if await relay.attach(tab) or tab not in _set_up:
        # A page behind another window still takes typing and focus as if it were in front
        await relay.cdp(tab, "Emulation.setFocusEmulationEnabled", {"enabled": True})
        _set_up.add(tab)


async def _world(tab):
    if tab not in _worlds:
        tree = await relay.cdp(tab, "Page.getFrameTree")
        frame = tree["frameTree"]["frame"]["id"]
        made = await relay.cdp(tab, "Page.createIsolatedWorld", {"frameId": frame, "worldName": _WORLD})
        _worlds[tab] = made["executionContextId"]
    return _worlds[tab]


async def _evaluate(tab, expression, world=True):
    """Run an expression in the tab and return its value."""
    params = {"expression": expression, "returnByValue": True}
    if world:
        params["contextId"] = await _world(tab)
    try:
        reply = await relay.cdp(tab, "Runtime.evaluate", params)
    except relay.RelayError as e:
        if world and "context" in str(e).lower():
            _worlds.pop(tab, None)
            raise _Stale()
        raise
    if reply.get("exceptionDetails"):
        detail = reply["exceptionDetails"]
        text = (detail.get("exception") or {}).get("description") or detail.get("text") or "error"
        raise relay.RelayError("The page's script failed: %s" % text[:200])
    return (reply.get("result") or {}).get("value")


async def _page(tab, call):
    """Run one of the page script's calls, putting the script there first. A page that
    changed since the last call gets it again, once."""
    await _attach(tab)
    for attempt in (0, 1):
        try:
            return await _evaluate(tab, JS + "\n__pfc." + call)
        except _Stale:
            if attempt:
                raise relay.RelayError("The page keeps changing: try again")


async def _on_ref(tab, call):
    """Run a call that needs a ref from the last snapshot, which a changed page no longer has."""
    await _attach(tab)
    try:
        value = await _evaluate(tab, "globalThis.__pfc ? __pfc.%s : null" % call)
    except _Stale:
        value = None
    if value is None:
        raise relay.RelayError("The page changed since the snapshot. Take a new snapshot.")
    if value.get("error"):
        raise relay.RelayError(value["error"])
    return value


def _options(args):
    out = {"maxChars": min(int(args.get("max_chars") or MAX_CHARS), MAX_CHARS)}
    for name in ("selector", "query"):
        if args.get(name):
            out[name] = str(args[name])
    return json.dumps(out)


async def _snapshot(tab, args):
    return await _page(tab, "snapshot(%s)" % _options(args))


async def _loaded(tab):
    """Wait for a page to finish loading, by asking it."""
    waited = 0
    state = None
    while waited < _LOAD_MS:
        await asyncio.sleep_ms(300)
        waited += 300
        try:
            state = await _evaluate(tab, "document.readyState", world=False)
        except relay.RelayError:
            continue
        if state == "complete":
            return True
    return state == "interactive"


async def _mouse(tab, kind, x, y, **more):
    params = {"type": kind, "x": x, "y": y}
    params.update(more)
    await relay.cdp(tab, "Input.dispatchMouseEvent", params)


async def _click(tab, ref, double=False):
    at = await _on_ref(tab, "point(%s)" % json.dumps(ref))
    x, y = at["x"], at["y"]
    await _mouse(tab, "mouseMoved", x, y)
    for count in ((1, 2) if double else (1,)):
        await _mouse(tab, "mousePressed", x, y, button="left", buttons=1, clickCount=count)
        await _mouse(tab, "mouseReleased", x, y, button="left", buttons=0, clickCount=count)


async def _press(tab, key):
    parts = str(key).split("+")
    name = parts[-1] or "+"
    modifiers = 0
    for m in parts[:-1]:
        if m not in _MODIFIERS:
            raise relay.RelayError("Unknown modifier %s" % m)
        modifiers |= _MODIFIERS[m]
    if name in _KEYS:
        code, vk, text = _KEYS[name]
        value = " " if name == "Space" else name
    elif len(name) == 1:
        value, text = name, name
        vk = ord(name.upper())
        code = "Key" + name.upper() if name.isalpha() else "Digit" + name if name.isdigit() else ""
    else:
        raise relay.RelayError("Unknown key %s" % name)
    params = {"key": value, "code": code, "windowsVirtualKeyCode": vk,
              "nativeVirtualKeyCode": vk, "modifiers": modifiers}
    down = dict(params)
    # With Control, Alt or Meta held a key is a shortcut and types nothing
    if text and not modifiers & 7:
        down["type"] = "keyDown"
        down["text"] = text
    else:
        down["type"] = "rawKeyDown"
    await relay.cdp(tab, "Input.dispatchKeyEvent", down)
    params["type"] = "keyUp"
    await relay.cdp(tab, "Input.dispatchKeyEvent", params)


async def _act(tab, args):
    kind = args.get("action")
    ref = args.get("ref")
    if kind in ("click", "type", "select") and not ref:
        return "Error: %s needs ref, from a snapshot" % kind
    if kind == "click":
        await _click(tab, ref, bool(args.get("double")))
        return "Clicked %s." % ref
    if kind == "type":
        text = args.get("text")
        if not isinstance(text, str):
            return "Error: type needs text"
        # A real click puts the caret in the field; then all of what it holds is
        # selected, so the text replaces it, as OpenClaw's type does
        await _click(tab, ref)
        await _on_ref(tab, "ready(%s)" % json.dumps(ref))
        if text:
            await relay.cdp(tab, "Input.insertText", {"text": text})
        else:
            await _press(tab, "Delete")
        if args.get("submit"):
            await _press(tab, "Enter")
        return "Typed %d characters into %s.%s" % (len(text), ref, " Pressed Enter." if args.get("submit") else "")
    if kind == "press":
        if not args.get("key"):
            return "Error: press needs key"
        await _attach(tab)
        await _press(tab, args["key"])
        return "Pressed %s." % args["key"]
    value = args.get("value")
    if not value:
        return "Error: select needs value"
    await _on_ref(tab, "choose(%s, %s)" % (json.dumps(ref), json.dumps([str(value)])))
    return "Selected %s in %s." % (value, ref)


def _web(url):
    return isinstance(url, str) and (url.startswith("https://") or url.startswith("http://"))


async def _guarded(work, action):
    try:
        return await work
    except relay.RelayError as e:
        return "Error: %s" % e
    except Exception as e:
        log("error", "browser: %s failed: %s" % (action, e), source="browser")
        return "Error: %s" % e


async def _look(args):
    action = args.get("action")
    if action == "status":
        s = relay.status()
        if not s["paired"]:
            return "No browser is paired with this board."
        if not s["connected"]:
            return "A browser is paired but not connected."
        return "Connected: %s, OpenClaw extension %s, %d tabs shared." % (
            s["browser"] or "Chrome", s["extension"] or "?", s["tabs"])
    if action == "tabs":
        if not relay.status()["connected"]:
            return "No browser is connected."
        lines = ["[%s] %s%s\n    %s" % (t.get("tabId"), (t.get("title") or "")[:100],
                                        " (in front)" if t.get("active") else "",
                                        (t.get("url") or "")[:300])
                 for t in relay.tabs()]
        return "\n".join(lines) or "The browser shares no tab."
    tab = _tab(args)
    if action == "text":
        return await _page(tab, "text(%s)" % _options(args))
    return await _snapshot(tab, args)


async def _act_on(args):
    action = args.get("action")
    if action == "open":
        url = args.get("url")
        if not _web(url):
            return "Error: open needs url, an http or https address"
        made = await relay.command("createTab", url=url)
        return "Opened tab %s." % made.get("tabId", "")
    tab = _tab(args)
    if action == "focus":
        await relay.command("activateTab", tabId=tab)
        return "Tab %s is in front." % tab
    if action == "close":
        await relay.command("closeTab", tabId=tab)
        _forget(tab)
        return "Closed tab %s." % tab
    if action == "navigate":
        url = args.get("url")
        if not _web(url):
            return "Error: navigate needs url, an http or https address"
        await _attach(tab)
        _worlds.pop(tab, None)
        went = await relay.cdp(tab, "Page.navigate", {"url": url})
        if went.get("errorText"):
            return "Error: the page didn't load: %s" % went["errorText"]
        done = await _loaded(tab)
        _worlds.pop(tab, None)
        page = await _snapshot(tab, args)
        return page if done else page + "\n(still loading)"
    return await _act(tab, args)


async def look(args):
    """browser_look: status, tabs, snapshot or text."""
    return await _guarded(_look(args), args.get("action"))


async def act(args):
    """browser_act: open, focus, close, navigate, click, type, press or select."""
    return await _guarded(_act_on(args), args.get("action"))

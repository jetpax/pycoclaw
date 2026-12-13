# === START_CONFIG_PARAMETERS ===
dict(
    info=dict(
        name="Look at a browser tab",
        description=(
            "Read the tabs of the user's Chrome that are shared with this board. action status says "
            "whether a browser is connected; tabs lists the shared tabs; snapshot lists a page's fields, "
            "buttons and links, each with a ref for browser_act; text reads its prose. tab picks one "
            "(default: the one in front). selector reads within a CSS selector; query keeps the "
            "snapshot's lines that hold all its words."
        ),
        effects=dict(readOnly=True, destructive=False, openWorld=True),
    ),
    args=dict(
        action=dict(label="What to look at", type=dict,
                    items=dict(status="whether a browser is connected", tabs="the shared tabs",
                               snapshot="the page's controls with refs", text="the page's prose"),
                    value="snapshot"),
        tab=dict(label="Tab id, from tabs", type=str, optional=True),
        selector=dict(label="CSS selector to read within", type=str, optional=True),
        query=dict(label="Words a snapshot line must hold", type=str, optional=True),
        max_chars=dict(label="Most characters back", type=int, min=200, max=8000, optional=True),
    ),
    safety=dict(timeout_s=30),
)
# === END_CONFIG_PARAMETERS ===
from lib.ext.browser import tabs


async def run(args, job):
    return await tabs.look({name: getattr(args, name) for name in
                            ("action", "tab", "selector", "query", "max_chars")})

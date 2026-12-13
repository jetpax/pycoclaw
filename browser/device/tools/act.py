# === START_CONFIG_PARAMETERS ===
dict(
    info=dict(
        name="Act in a browser tab",
        description=(
            "Work in a tab of the user's Chrome that is shared with this board, signed in as them. "
            "click, type and select take a ref from browser_look's latest snapshot of that tab; type "
            "replaces what the field holds. navigate loads url in the tab and gives its new snapshot; "
            "open makes a new tab at url. press sends a key, such as Enter or Control+Enter. tab picks "
            "one (default: the one in front)."
        ),
        effects=dict(readOnly=False, destructive=True, openWorld=True),
    ),
    args=dict(
        action=dict(label="What to do", type=dict,
                    items=dict(click="click ref", type="type text into ref", select="choose value in ref",
                               press="press key", navigate="load url in the tab", open="a new tab at url",
                               focus="bring the tab to the front", close="close the tab")),
        tab=dict(label="Tab id, from browser_look tabs", type=str, optional=True),
        ref=dict(label="Ref from a snapshot", type=str, optional=True),
        text=dict(label="Text to type", type=str, optional=True),
        submit=dict(label="Press Enter after typing", type=bool, optional=True),
        key=dict(label="Key to press", type=str, optional=True),
        value=dict(label="Option to choose, its value or label", type=str, optional=True),
        url=dict(label="An http or https address", type=str, optional=True),
        double=dict(label="Double-click", type=bool, optional=True),
    ),
    safety=dict(timeout_s=45),
)
# === END_CONFIG_PARAMETERS ===
from lib.ext.browser import tabs


async def run(args, job):
    return await tabs.act({name: getattr(args, name) for name in
                           ("action", "tab", "ref", "text", "submit", "key", "value", "url", "double")})

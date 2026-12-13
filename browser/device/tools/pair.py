# === START_CONFIG_PARAMETERS ===
dict(
    info=dict(
        name="Pair a browser",
        description=(
            "Whether a Chrome is paired with this board through the OpenClaw extension, and connected. "
            "pair gives what pairing needs: the pairing string to paste into the extension, which is a "
            "password, the board's name in it, and the board's certificate, which the computer must "
            "trust first. forget unpairs the browser."
        ),
        effects=dict(readOnly=False, destructive=False, openWorld=False),
    ),
    args=dict(
        pair=dict(label="Give what pairing needs", type=bool, optional=True),
        forget=dict(label="Unpair the browser", type=bool, optional=True),
    ),
    safety=dict(confirm=True),
)
# === END_CONFIG_PARAMETERS ===
from lib.ext.browser import relay


async def run(args, job):
    if args.forget:
        relay.forget()
    out = {"browser": relay.status()}
    if args.pair:
        out["pairing"] = relay.pairing()
        out["host"] = relay.own_name()
        out["certificate"] = relay.certificate()
        out["browser"] = relay.status()
    return out

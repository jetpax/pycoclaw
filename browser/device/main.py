# The Browser App at boot, as botIQ runs any App's main.py: open the path OpenClaw's Chrome
# extension dials once the board's web server is up and a browser has been paired, and keep
# the connection (relay.keep()). Until a browser is paired it only wakes now and then.
from lib.ext.browser import relay


async def run():
    await relay.keep()

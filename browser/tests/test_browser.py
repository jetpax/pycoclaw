"""The Browser App against a real page, on a computer's Python 3, from the repo's top:

    python3 browser/tests/test_browser.py

browser/device (relay.py, page.py, tabs.py and the tools) with the board's WebSocket server
stood in for, and OpenClaw's Chrome extension stood in for by browser/dev/stand_in.mjs:
OpenClaw's own client code proves the pairing key, and a headless Chrome on a throwaway
profile takes the page commands. The page is a small forum served from here. It needs Node,
Chrome and an OpenClaw checkout (~/github/openclaw, or OPENCLAW_DIR); without them it says so
and passes.
"""
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
DEVICE = os.path.join(APP, 'device')
OPENCLAW = os.environ.get('OPENCLAW_DIR') or os.path.expanduser('~/github/openclaw')
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
missing = [w for w, ok in (('Node', shutil.which('node')), ('Chrome', os.path.exists(CHROME)),
                           ('an OpenClaw checkout', os.path.isdir(OPENCLAW + '/extensions/browser')))
           if not ok]
if missing:
    print('ok   skipped: needs ' + ', '.join(missing))
    sys.exit(0)

fails = []


def check(what, ok, said=''):
    print(('ok   ' if ok else 'FAIL ') + what + ('' if ok else '  ' + str(said)[:300]))
    if not ok:
        fails.append(what)


# What MicroPython has and a computer's Python doesn't
asyncio.wait_for_ms = lambda aw, ms: asyncio.wait_for(aw, ms / 1000)
asyncio.sleep_ms = lambda ms: asyncio.sleep(ms / 1000)
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_diff = lambda a, b: a - b

# The board's modules the App uses, and the App as the package botIQ makes of its folder
for name in ('lib', 'lib.sys', 'lib.ext'):
    sys.modules[name] = types.ModuleType(name)
    sys.modules[name].__path__ = []
log = types.ModuleType('lib.sys.log')
log.log = lambda *a, **k: None
sys.modules['lib.sys.log'] = log
network = types.ModuleType('network')
network.hostname = lambda: 'pybot-test'
sys.modules['network'] = network
package = types.ModuleType('lib.ext.browser')
package.__path__ = [DEVICE]
sys.modules['lib.ext.browser'] = package
STORE = os.path.join(tempfile.mkdtemp(prefix='browser-app-'), 'browser.json')
CERT = os.path.join(os.path.dirname(STORE), 'servercert.pem')
with open(CERT, 'w') as f:
    f.write('-----BEGIN CERTIFICATE-----\nMIIBstandin\n-----END CERTIFICATE-----\n')
settings = types.ModuleType('lib.sys.settings')
settings.get = lambda key, default=None: CERT if key == 'server.https_cert_file' else default
sys.modules['lib.sys.settings'] = sys.modules['lib.sys'].settings = settings

KEY = '5a' * 32     # a made-up pairing key
CLIENT = 2          # the WebSocket server's number for the extension's connection

# The board's WebSocket server: a route's frames go to its callback, and what the relay
# sends goes down the stand-in's stdin
ws = types.ModuleType('wsserver')
ws.CONNECT, ws.DISCONNECT, ws.MESSAGE = 0, 1, 2
ws.routes = {}
ws.biggest = 0      # the longest frame the board was sent
ws.stdin = None


def _route(path, subprotocol, callback):
    ws.routes[path] = (subprotocol, callback)
    return True


def _send(client, data):
    ws.stdin.write(data.encode() + b'\n')
    return True


ws.route, ws.send = _route, _send
ws.close = lambda client: True
ws.is_connected = lambda client: True
sys.modules['wsserver'] = ws

PAGE = """<!doctype html><meta charset="utf-8"><title>Test forum</title>
<nav><a href="/other">Other page</a> <a href="/links">Links</a></nav>
<main>
<h1>Board status reports</h1>
<article><p>The first post, with some prose in it.</p></article>
<form id="f">
<label for="t">Title</label><input id="t" name="title" value="old title">
<label for="c">Category</label><select id="c" name="category"><option value="g">General</option><option value="i">Ideas</option></select>
<label>Password <input type="password" name="pw" value="hunter2"></label>
<textarea name="message" aria-label="Message" placeholder="Write a reply">old text</textarea>
<div id="rich" contenteditable="true" aria-label="Rich text">old rich</div>
<label><input type="checkbox" name="notify"> Notify me</label>
<button type="button"><svg width="16" height="16"></svg></button>
<button type="button" aria-labelledby="tip"><svg width="16" height="16"></svg></button><span id="tip" hidden>Attach a file</span>
<button type="submit">Post</button>
</form>
<pre id="out"></pre>
</main>
<script>
let clickTrusted = null;
document.addEventListener('click', e => { clickTrusted = e.isTrusted; }, true);
document.getElementById('f').addEventListener('submit', async e => {
  e.preventDefault();
  const d = new FormData(e.target);
  const body = {title: d.get('title'), category: d.get('category'), message: d.get('message'),
                notify: d.get('notify') === 'on', rich: document.getElementById('rich').innerText,
                trusted: e.isTrusted && clickTrusted};
  await fetch('/post', {method: 'POST', body: JSON.stringify(body)});
  document.getElementById('out').textContent = 'Posted: ' + body.message;
});
</script>"""
OTHER = '<!doctype html><title>Other</title><h1>Another page</h1><a href="/">Back to the forum</a>'
LINKS = ('<!doctype html><title>Links</title><input aria-label="Search">'
         + ''.join('<a href="/l%d">A link with a fairly long name, number %d</a> ' % (i, i) for i in range(300)))
posted = []


class Forum(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = {'/': PAGE, '/other': OTHER, '/links': LINKS}.get(self.path, '<title>Nothing</title>')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        posted.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        self.send_response(204)
        self.end_headers()


async def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Forum)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = 'http://127.0.0.1:%d' % server.server_port

    from lib.ext.browser import relay, tabs
    relay.STORE = STORE
    with open(STORE, 'w') as f:
        json.dump({'key': KEY}, f)

    def tool(name):
        """A tool file as botIQ calls it: its block checked, then run(args, job) with every
        argument it names, None where not given."""
        text = open(os.path.join(DEVICE, 'tools', name + '.py')).read()
        a = text.index('# === START_CONFIG_PARAMETERS ===') + len('# === START_CONFIG_PARAMETERS ===')
        block = eval(text[a:text.index('# === END_CONFIG_PARAMETERS ===')].strip())
        module = types.ModuleType('lib.ext.browser.tools.' + name)
        exec(compile(text, name + '.py', 'exec'), module.__dict__)

        async def call(given):
            for arg in given:
                assert arg in block['args'], 'browser_%s has no argument %s' % (name, arg)
            values = {k: given.get(k, spec.get('value')) for k, spec in block['args'].items()}
            return await module.run(types.SimpleNamespace(**values), None)
        return call, block

    look, look_block = tool('look')
    act, act_block = tool('act')
    pair, pair_block = tool('pair')
    check('looking changes nothing and acting is marked as changing things',
          look_block['info']['effects']['readOnly'] and act_block['info']['effects']['destructive'])
    check('pairing asks an agent to confirm', pair_block['safety'].get('confirm') is True)

    async def browser(args):
        """The old single tool's calls, sent to look or act."""
        args = dict(args)
        action = args.pop('action')
        if action == 'act':
            action = args.pop('kind')
        if 'targetId' in args:
            args['tab'] = args.pop('targetId')
        if 'targetUrl' in args:
            args['url'] = args.pop('targetUrl')
        if 'maxChars' in args:
            args['max_chars'] = args.pop('maxChars')
        if 'doubleClick' in args:
            args['double'] = args.pop('doubleClick')
        if 'values' in args:
            args['value'] = args.pop('values')[0]
        args['action'] = action
        return await (look if action in ('status', 'tabs', 'snapshot', 'text') else act)(args)

    check('with no browser, status says so', 'not connected' in await browser({'action': 'status'}))
    route = ws.route
    del ws.route
    try:
        relay.pairing()
        refused = ''
    except relay.RelayError as e:
        refused = str(e)
    check('on firmware without the path, pairing says it needs an update',
          'needs an update' in refused and relay.status()['routable'] is False, refused)
    ws.route = route
    check('the relay opens its path with the extension\'s subprotocol',
          relay.start() and ws.routes.get('/browser/extension', ('',))[0] == 'openclaw-extension-relay.v2')
    callback = ws.routes['/browser/extension'][1]
    said = await pair({'pair': True})
    check('pairing gives the name of the board, the path and the key',
          said['pairing'] == 'wss://pybot-test.local/browser/extension#' + KEY and said['host'] == 'pybot-test.local', said)
    check('and the certificate the computer must trust', said['certificate'].startswith('-----BEGIN CERTIFICATE-----'))

    rig = await asyncio.create_subprocess_exec(
        'node', os.path.join(APP, 'dev', 'stand_in.mjs'), '--stdio', '--key', KEY,
        '--openclaw', OPENCLAW, '--url', site + '/',
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=8 * 1024 * 1024)
    ws.stdin = rig.stdin
    callback(CLIENT, ws.CONNECT, None)

    async def frames():
        while True:
            line = await rig.stdout.readline()
            if not line:
                return
            ws.biggest = max(ws.biggest, len(line))
            callback(CLIENT, ws.MESSAGE, line.decode().rstrip('\n'))

    reader = asyncio.ensure_future(frames())
    try:
        for _ in range(100):
            if relay.status()['connected'] and any('Test forum' in (t.get('title') or '') for t in relay.tabs()):
                break
            await asyncio.sleep(0.1)
        check('OpenClaw\'s own client code takes the relay\'s proofs', relay.status()['connected'])
        said = await browser({'action': 'status'})
        check('status names the browser', said.startswith('Connected:') and '1 tabs' in said, said)
        said = await browser({'action': 'tabs'})
        check('tabs lists the shared tab', 'Test forum' in said and site in said, said)

        page = await browser({'action': 'snapshot'})
        refs = dict((name, ref) for name, ref in re.findall(r'- \w+ "([^"]*)".*\[ref=(e\d+)\]', page))
        check('a snapshot names the page', page.startswith('Page: Test forum\nURL: ' + site), page)
        check('it lists the fields with what they hold',
              '- textbox "Title" value="old title"' in page and '- combobox "Category" value="General"' in page
              and '- textbox "Message" value="old text"' in page and '- textbox "Rich text" value="old rich"' in page, page)
        check('and the buttons, links, checkbox and heading',
              '- button "Post"' in page and '- link "Other page"' in page and '- checkbox "Notify me"' in page
              and '- heading "Board status reports"' in page, page)
        check('a button is named by what labels it', '- button "Attach a file"' in page, page)
        check('a control with no name is left out and counted', '(1 controls with no name left out)' in page, page)
        check('a password never leaves the page', 'hunter2' not in page and '- textbox "Password" [ref=' in page, page)

        message = 'uptime 3 h · free 1.2 MB\nsignal −58 dBm'
        said = [await browser({'action': 'act', 'kind': 'type', 'ref': refs['Title'], 'text': 'Status 14:02'}),
                await browser({'action': 'act', 'kind': 'type', 'ref': refs['Message'], 'text': message}),
                await browser({'action': 'act', 'kind': 'type', 'ref': refs['Rich text'], 'text': 'A bold claim'}),
                await browser({'action': 'act', 'kind': 'select', 'ref': refs['Category'], 'values': ['Ideas']}),
                await browser({'action': 'act', 'kind': 'click', 'ref': refs['Notify me']}),
                await browser({'action': 'act', 'kind': 'click', 'ref': refs['Post']})]
        check('typing, choosing and clicking are answered plainly',
              not any(s.startswith('Error') for s in said) and said[1].startswith('Typed %d characters' % len(message)), said)
        for _ in range(50):
            if posted:
                break
            await asyncio.sleep(0.1)
        got = posted[0] if posted else {}
        check('the forum got the post', bool(posted))
        check('typed text replaced what the fields held, to the character',
              got.get('title') == 'Status 14:02' and got.get('message') == message and got.get('rich') == 'A bold claim', got)
        check('the option and the checkbox were set', got.get('category') == 'i' and got.get('notify') is True, got)
        check('the page took the click and the submit as real ones', got.get('trusted') is True, got)

        for _ in range(50):
            said = await browser({'action': 'text', 'selector': '#out'})
            if said:
                break
            await asyncio.sleep(0.1)
        check('text reads what the page then says', said == 'Posted: ' + message, said)
        said = await browser({'action': 'text', 'maxChars': 20})
        check('text is cut in the page', said.startswith('The first post, with') and 'more characters)' in said, said)

        said = await browser({'action': 'navigate', 'url': site + '/other'})
        check('navigate answers with the new page', said.startswith('Page: Other') and '- link "Back to the forum"' in said, said)
        said = await browser({'action': 'act', 'kind': 'click', 'ref': refs['Post']})
        check('a ref from the page before is refused', said.startswith('Error') and 'snapshot' in said, said)
        said = await browser({'action': 'act', 'kind': 'click', 'ref': 'e1'})
        check('a link is clicked through', not said.startswith('Error'), said)
        for _ in range(50):
            page = await browser({'action': 'snapshot', 'query': 'post button'})
            if 'Test forum' in page:
                break
            await asyncio.sleep(0.1)
        check('and a snapshot can keep only the lines asked for',
              page.count('[ref=') == 1 and '- button "Post"' in page, page)

        page = await browser({'action': 'navigate', 'url': site + '/links'})
        check('a page with too many links leaves them out and says so',
              len(page) <= 8400 and '300 links left out' in page and '"Search"' in page, page[:400])
        page = await browser({'action': 'snapshot', 'maxChars': 2000})
        check('and a snapshot can be asked to be shorter', len(page) <= 2400 and 'links left out' in page, len(page))
        said = await browser({'action': 'navigate', 'url': 'javascript:alert(1)'})
        check('only web addresses are opened', said.startswith('Error'), said)

        said = await browser({'action': 'open', 'targetUrl': site + '/other'})
        check('open makes a tab', said.startswith('Opened tab'), said)
        for _ in range(50):
            if len(relay.tabs()) == 2:
                break
            await asyncio.sleep(0.1)
        new = said.split()[-1].rstrip('.')
        said = await browser({'action': 'snapshot'})
        check('with two tabs and none named, the one in front is used', said.startswith('Page: Links'), said[:80])
        said = await browser({'action': 'text', 'targetId': new})
        check('a tab is named by its id', 'Another page' in said, said)
        said = await browser({'action': 'close', 'targetId': new})
        check('close closes it', said.startswith('Closed'), said)
        check('nothing sent to the board was large', ws.biggest < 16000, ws.biggest)
        print('     the longest frame the board was sent: %d bytes' % ws.biggest)

        callback(CLIENT, ws.DISCONNECT, None)
        said = await browser({'action': 'snapshot'})
        check('with the browser gone, the tool says so', said.startswith('Error'), said)
    finally:
        reader.cancel()
        rig.terminate()
        await rig.wait()
        server.shutdown()


asyncio.run(main())
print('%d failed' % len(fails) if fails else 'all passed')
sys.exit(1 if fails else 0)

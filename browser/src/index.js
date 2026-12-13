/**
 * The Browser App's page in Studio: pair the person's own Chrome with the board, through
 * OpenClaw's Chrome extension, so an agent on the board (PFC) can work on the tabs they share.
 *
 * Everything goes through the board's browser_pair tool. An extension can't use the exception
 * a person makes on Chrome's certificate warning page, so Chrome has to trust the board's own
 * certificate once: the page hands it out, to import in Chrome's certificate manager under
 * Installed by you (the same steps on every system). The certificate names this board alone and can't vouch for anything
 * else (Studio's setup makes it with cA false, server use only).
 */

const STORE = 'https://chromewebstore.google.com/detail/openclaw/kcdjddhmeafeomebliikmbpblkmkfoig'
// Chrome's Installed by you page. A page can't open or link to chrome:// addresses, so the
// person pastes it
const CERTS = 'chrome://certificate-manager/localcerts/usercerts'

export default function App(studio) {
  const { html, signal, device, ui, Panel, toast } = studio
  const tell = e => toast(e.message || String(e))
  const state = signal(null)        // browser_pair's {browser}, once asked
  const steps = signal(null)        // {pairing, host, certificate}, once asked for them
  const busy = signal(false)

  async function ask(args = {}) {
    busy.value = true
    try {
      const out = await device.call('browser_pair', args)
      state.value = out.browser
      if (out.pairing) steps.value = { pairing: out.pairing, host: out.host, certificate: out.certificate }
    } catch (e) {
      tell(e)
    }
    busy.value = false
  }

  const copy = (text, what) => navigator.clipboard.writeText(text).then(() => toast(`${what} copied`))
  const certFile = host => `${host}.crt`
  function download(p) {
    const url = URL.createObjectURL(new Blob([p.certificate], { type: 'application/pkix-cert' }))
    const a = document.createElement('a')
    a.href = url
    a.download = certFile(p.host)
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  function browserPanel() {
    if (!device.connected.value) return html`<${Panel} title="Browser"><p class="br-note">Connect a board to pair a browser with it.</p><//>`
    if (state.value === null && !busy.value) queueMicrotask(() => ask())
    const b = state.value || {}
    const p = steps.value
    const chip = b.connected ? html`<${ui.Chip} tone="ok">Connected<//>` : html`<${ui.Chip} tone="idle">${b.paired ? 'Paired' : 'Not paired'}<//>`
    return html`
      <${Panel} title="Browser" tools=${html`<${ui.Button} variant="quiet" onClick=${() => ask()}>Refresh<//>`}>
        <div class="br">
          <${ui.Card} title="Your Chrome" actions=${chip}>
            <p class="br-note">An agent on this board, such as PFC, can work on pages in your own Chrome, signed in as you, through the OpenClaw extension. It reaches only the tabs you share with it there, and it acts on them only when you ask in a chat or give a job a standing order.</p>
            ${b.connected ? html`<p class="br-note">${b.browser}, OpenClaw extension ${b.extension} · ${b.tabs} ${b.tabs === 1 ? 'tab' : 'tabs'} shared</p>` : null}
            ${b.routable === false ? html`<p class="br-note">This board's firmware can't take a browser yet: it needs a firmware update that has it.</p>` : html`
            <div class="br-actions">
              <${ui.Button} disabled=${busy.value} onClick=${() => ask({ pair: true })}>${b.paired ? 'Show the pairing steps' : 'Pair a browser'}<//>
              ${b.paired ? html`<${ui.Button} variant="quiet" disabled=${busy.value}
                onClick=${() => { if (confirm('Unpair the browser from this board?')) { steps.value = null; ask({ forget: true }) } }}>Unpair<//>` : null}
            </div>`}
          <//>
          ${p ? html`
          <${ui.Card} title="Pairing">
            <ol class="br-steps">
              <li>Add the OpenClaw extension to Chrome, from the <a href=${STORE} target="_blank" rel="noopener">Chrome Web Store</a>.</li>
              <li>Have Chrome trust this board's certificate, once: Chrome's warning page isn't enough for an extension. The certificate names this board alone. Download it, then open this address in a new tab, and under Trusted certificates choose Import and pick ${certFile(p.host)}.
                <code class="br-code">${CERTS}</code>
                <div class="br-actions">
                  <${ui.Button} variant="quiet" onClick=${() => download(p)}>Download the certificate<//>
                  <${ui.Button} variant="quiet" onClick=${() => copy(CERTS, 'Address')}>Copy the address<//>
                </div></li>
              <li>In the extension's settings, paste the pairing string into Advanced manual pairing and press Pair manually. Keep the string private: it is a password.
                <div class="br-actions"><${ui.Button} variant="quiet" onClick=${() => copy(p.pairing, 'Pairing string')}>Copy the pairing string<//></div></li>
              <li>On a page the agent should work on, click the extension's icon and choose Allow on this tab.</li>
            </ol>
          <//>` : null}
        </div>
      <//>`
  }

  return { browser: browserPanel }
}

/**
 * The Browser App's page in Studio: pair the person's own Chrome with the board, through
 * OpenClaw's Chrome extension, so an agent on the board (PFC) can work on the tabs they share.
 *
 * Everything goes through the board's browser_pair tool. An extension can't use the exception
 * a person makes on Chrome's certificate warning page, so the computer has to trust the
 * board's own certificate once: the page hands out the certificate and the command for it.
 */

const STORE = 'https://chromewebstore.google.com/detail/openclaw/kcdjddhmeafeomebliikmbpblkmkfoig'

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
    const url = URL.createObjectURL(new Blob([p.certificate], { type: 'application/x-x509-ca-cert' }))
    const a = document.createElement('a')
    a.href = url
    a.download = certFile(p.host)
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  // The command that has this computer trust the certificate, for its system
  function trust(host) {
    const file = certFile(host)
    if (/Mac/i.test(navigator.platform)) return `security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db ~/Downloads/${file}`
    if (/Win/i.test(navigator.platform)) return `certutil -user -addstore Root "%USERPROFILE%\\Downloads\\${file}"`
    return `certutil -d sql:$HOME/.pki/nssdb -A -t "P,," -n ${host} -i ~/Downloads/${file}`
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
              <li>Have this computer trust the certificate of this board, once: Chrome's warning page isn't enough for an extension. Download the certificate, then run this in a terminal.
                <code class="br-code">${trust(p.host)}</code>
                <div class="br-actions">
                  <${ui.Button} variant="quiet" onClick=${() => download(p)}>Download the certificate<//>
                  <${ui.Button} variant="quiet" onClick=${() => copy(trust(p.host), 'Command')}>Copy the command<//>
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

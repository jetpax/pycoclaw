/**
 * The Browser App's page in Studio: pair the person's own Chrome with the board, through
 * OpenClaw's Chrome extension, so an agent on the board (PFC) can work on the tabs they share.
 *
 * One card. Until Chrome is connected it shows the pairing steps, one action each with its
 * button beside it; once connected, what is connected, and the steps only when asked for.
 *
 * Everything goes through the board's browser_pair tool. An extension can't use the exception
 * a person makes on Chrome's certificate warning page, so Chrome has to trust the board's own
 * certificate once: the page hands it out, to import in Chrome's certificate manager under
 * Installed by you (the same steps on every system). The certificate names this board alone
 * and can't vouch for anything else (Studio's setup makes it with cA false, server use only).
 *
 * A page can't tell whether the extension is installed: OpenClaw's shows nothing to websites
 * (no web-accessible resources, no externally_connectable), so step 1 says "if you haven't".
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
  const open = signal(false)        // the steps shown while connected
  const busy = signal(false)
  let asked = false                 // the steps asked for once on this page, so a failure doesn't repeat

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

  // The steps' pairing string and certificate, the first time they are shown. Pairing makes
  // the key if the board has none: it is only any use pasted into an extension.
  function wantSteps() {
    if (steps.value || asked || busy.value) return
    asked = true
    queueMicrotask(() => ask({ pair: true }))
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
  // "Chrome/158.0.0.0" as "Chrome 158"
  const named = browser => String(browser || 'Chrome').replace(/\/(\d+)[\d.]*/, ' $1')

  function unpair() {
    if (!confirm('Unpair the browser from this board?')) return
    steps.value = null
    asked = false
    open.value = false
    ask({ forget: true })
  }

  const step = (n, text, action, under) => html`
    <li class="br-step">
      <span class="br-num">${n}</span>
      <span class="br-text">${text}${under || null}</span>
      ${action || null}
    </li>`

  function stepList(p) {
    if (!p) return html`<p class="br-note">${busy.value ? 'Getting the pairing steps…' : ''}</p>`
    return html`
      <ol class="br-steps">
        ${step(1, "Add the OpenClaw extension to Chrome (if you haven't already).",
          html`<a class="ui-button" data-variant="default" data-size="m" href=${STORE} target="_blank" rel="noopener">Chrome Web Store</a>`)}
        ${step(2, "Download this board's certificate.",
          html`<${ui.Button} onClick=${() => download(p)}>Download<//>`)}
        ${step(3, 'Paste this address into a new tab, choose Import under Trusted certificates, and pick the certificate.',
          html`<${ui.Button} onClick=${() => copy(CERTS, 'Address')}>Copy address<//>`,
          html`<code class="br-addr">${CERTS}</code>`)}
        ${step(4, "In the extension's settings, paste the pairing string under Advanced manual pairing and press Pair manually.",
          html`<${ui.Button} onClick=${() => copy(p.pairing, 'Pairing string')}>Copy pairing string<//>`,
          html`<small class="br-sub">It works like a password: keep it private.</small>`)}
        ${step(5, "On a page for the agent, click the extension's icon and choose Allow on this tab.")}
      </ol>`
  }

  function browserPanel() {
    if (!device.connected.value) return html`<${Panel} title="Browser"><p class="br-note">Connect a board to pair a browser with it.</p><//>`
    if (state.value === null && !busy.value) queueMicrotask(() => ask())
    const b = state.value || {}
    const chip = b.connected ? html`<${ui.Chip} tone="ok">Connected<//>` : html`<${ui.Chip} tone="idle">Not connected<//>`
    const showSteps = state.value !== null && b.routable !== false && (!b.connected || open.value)
    if (showSteps) wantSteps()
    return html`
      <${Panel} title="Browser" tools=${html`<${ui.Button} variant="quiet" onClick=${() => ask()}>Refresh<//>`}>
        <${ui.Card} title="Your Chrome" actions=${chip}>
          <p class="br-note">An agent on this board, such as PFC, can work in the Chrome tabs you share with it, when you ask it to.</p>
          ${b.routable === false ? html`<p class="br-note">This board's firmware can't take a browser yet: it needs a firmware update that has it.</p>` : null}
          ${b.connected ? html`<p class="br-line">${named(b.browser)} · OpenClaw ${b.extension} · ${b.tabs} ${b.tabs === 1 ? 'tab' : 'tabs'} shared</p>` : null}
          ${showSteps ? stepList(steps.value) : null}
          ${b.connected || b.paired ? html`
          <div class="br-actions">
            ${b.connected ? html`<${ui.Button} variant="quiet" onClick=${() => { open.value = !open.value }}>${open.value ? 'Hide the pairing steps' : 'Show the pairing steps'}<//>` : null}
            ${b.paired ? html`<${ui.Button} variant="quiet" disabled=${busy.value} onClick=${unpair}>Unpair<//>` : null}
          </div>` : null}
        <//>
      <//>`
  }

  return { browser: browserPanel }
}

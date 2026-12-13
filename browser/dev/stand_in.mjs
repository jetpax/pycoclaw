#!/usr/bin/env node
// A stand-in for OpenClaw's Chrome extension, for trying PFC's browser relay and tool
// without a person's Chrome. It proves the pairing key with OpenClaw's own client code
// (relay-auth-v2.js), then serves the extension's commands (attach, detach, cdp,
// createTab, closeTab, activateTab) from a headless Chrome it starts on a throwaway
// profile, so nothing here is signed in to anything.
//
//   node tools/browser_stand_in.mjs --pairing 'wss://<board>/browser/extension#<key>' --insecure [--url <page>]
//   node tools/browser_stand_in.mjs --stdio --key <64 hex> [--url <page>]
//
// --stdio carries the relay's frames as JSON lines on stdin and stdout, for the host tests.
// --insecure takes the board's self-signed certificate. --openclaw <dir> is the OpenClaw
// checkout to take the client code from (default ~/github/openclaw).

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";

const argv = process.argv.slice(2);
const flag = (name) => argv.includes("--" + name);
const option = (name) => (argv.includes("--" + name) ? argv[argv.indexOf("--" + name) + 1] : undefined);
const log = (...words) => console.error("[stand-in]", ...words);

const openclaw = option("openclaw") || join(homedir(), "github/openclaw");
const { createExtensionRelayAuthClient, EXTENSION_RELAY_V2_PROTOCOL } = await import(
  join(openclaw, "extensions/browser/chrome-extension/modules/relay-auth-v2.js")
);

const stdio = flag("stdio");
const pairing = option("pairing");
const relayUrl = stdio ? "wss://stand-in/browser/extension" : pairing?.split("#")[0];
const token = stdio ? option("key") : pairing?.split("#")[1];
if (!relayUrl || !/^[0-9a-f]{64}$/.test(token || "")) {
  log("give --pairing 'wss://host/browser/extension#<key>', or --stdio --key <64 hex>");
  process.exit(2);
}
if (flag("insecure")) {
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0";
}

// ---------------------------------------------------------------------------
// Chrome
// ---------------------------------------------------------------------------

const CHROME = option("chrome") || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const profile = mkdtempSync(join(tmpdir(), "pfc-stand-in-"));
const chrome = spawn(
  CHROME,
  ["--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile, "--no-first-run",
    "--no-default-browser-check", "--window-size=1280,900", "about:blank"],
  { stdio: ["ignore", "ignore", "pipe"] },
);
const quit = (code) => {
  chrome.kill();
  try {
    rmSync(profile, { recursive: true, force: true });
  } catch {}
  process.exit(code);
};
process.on("SIGINT", () => quit(0));
process.on("SIGTERM", () => quit(0));

const browserUrl = await new Promise((resolve, reject) => {
  chrome.stderr.on("data", (data) => {
    const found = /DevTools listening on (ws:\/\/\S+)/.exec(String(data));
    if (found) resolve(found[1]);
  });
  chrome.on("exit", () => reject(new Error("Chrome exited before it listened")));
});

const cdp = new WebSocket(browserUrl);
await new Promise((resolve, reject) => {
  cdp.addEventListener("open", resolve);
  cdp.addEventListener("error", () => reject(new Error("no connection to Chrome")));
});
let nextId = 0;
const waiting = new Map();
const send = (method, params = {}, sessionId) =>
  new Promise((resolve, reject) => {
    const id = ++nextId;
    waiting.set(id, { resolve, reject });
    cdp.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });

// The extension names a tab by Chrome's tab id, a number. Here one is made up per page.
const tabs = new Map(); // tabId -> { targetId, url, title, sessionId }
let nextTab = 100;
const tabOfTarget = (targetId) => [...tabs].find(([, t]) => t.targetId === targetId)?.[0];
const tabOfSession = (sessionId) => [...tabs].find(([, t]) => t.sessionId === sessionId)?.[0];
const note = (info) => {
  if (info.type !== "page") return undefined;
  let id = tabOfTarget(info.targetId);
  if (id === undefined) {
    id = nextTab++;
    tabs.set(id, { targetId: info.targetId });
  }
  Object.assign(tabs.get(id), { url: info.url, title: info.title });
  return id;
};
const tabList = () => [...tabs].map(([tabId, t], i) => ({ tabId, url: t.url ?? "", title: t.title ?? "", active: i === 0 }));
const tab = (tabId) => {
  const found = tabs.get(tabId);
  if (!found) throw new Error("tab " + tabId + " is not shared");
  return found;
};

let authenticated = false;
let out = () => {};
const publish = () => authenticated && out({ type: "tabs", tabs: tabList() });

cdp.addEventListener("message", (event) => {
  const message = JSON.parse(event.data);
  if (message.id) {
    const waiter = waiting.get(message.id);
    waiting.delete(message.id);
    if (message.error) waiter.reject(new Error(message.error.message || JSON.stringify(message.error)));
    else waiter.resolve(message.result);
    return;
  }
  if (message.method === "Target.targetCreated" || message.method === "Target.targetInfoChanged") {
    if (note(message.params.targetInfo) !== undefined) publish();
  } else if (message.method === "Target.targetDestroyed") {
    const id = tabOfTarget(message.params.targetId);
    if (id !== undefined) {
      tabs.delete(id);
      publish();
    }
  } else if (message.sessionId && authenticated) {
    const id = tabOfSession(message.sessionId);
    if (id !== undefined) out({ type: "cdpEvent", tabId: id, method: message.method, params: message.params });
  }
});
await send("Target.setDiscoverTargets", { discover: true });
// A page's title isn't always announced once it has loaded, so look
setInterval(async () => {
  try {
    const before = JSON.stringify(tabList());
    for (const info of (await send("Target.getTargets")).targetInfos) note(info);
    if (JSON.stringify(tabList()) !== before) publish();
  } catch {}
}, 500);
if (option("url")) {
  const first = [...tabs.values()][0];
  const { sessionId } = await send("Target.attachToTarget", { targetId: first.targetId, flatten: true });
  await send("Page.navigate", { url: option("url") }, sessionId);
  await send("Target.detachFromTarget", { sessionId });
}

// ---------------------------------------------------------------------------
// The extension's commands (modules/relay-command-handler.js)
// ---------------------------------------------------------------------------

async function command(message) {
  const { seq } = message;
  try {
    switch (message.type) {
      case "ping":
        out({ type: "pong" });
        return;
      case "attach": {
        const t = tab(message.tabId);
        if (!t.sessionId) {
          t.sessionId = (await send("Target.attachToTarget", { targetId: t.targetId, flatten: true })).sessionId;
        }
        out({ type: "result", seq, result: { targetId: t.targetId } });
        return;
      }
      case "detach": {
        const t = tab(message.tabId);
        if (t.sessionId) await send("Target.detachFromTarget", { sessionId: t.sessionId });
        t.sessionId = undefined;
        out({ type: "result", seq, result: {} });
        return;
      }
      case "cdp": {
        const t = tab(message.tabId);
        if (!t.sessionId) throw new Error("debugger is not attached to tab " + message.tabId);
        const result = await send(message.method, message.params ?? {}, t.sessionId);
        out({ type: "result", seq, result: result ?? {} });
        return;
      }
      case "createTab": {
        const { targetId } = await send("Target.createTarget", { url: message.url });
        const tabId = note({ type: "page", targetId, url: message.url, title: "" });
        out({ type: "result", seq, result: { tabId, targetId } });
        return;
      }
      case "closeTab":
        await send("Target.closeTarget", { targetId: tab(message.tabId).targetId });
        out({ type: "result", seq, result: {} });
        return;
      case "activateTab":
        await send("Target.activateTarget", { targetId: tab(message.tabId).targetId });
        out({ type: "result", seq, result: {} });
        return;
      default:
        if (typeof seq === "number") out({ type: "error", seq, message: "unknown relay command: " + message.type });
    }
  } catch (error) {
    if (typeof seq === "number") out({ type: "error", seq, message: error instanceof Error ? error.message : String(error) });
  }
}

// ---------------------------------------------------------------------------
// The relay: prove the key (modules/relay-connection.js), then serve
// ---------------------------------------------------------------------------

const auth = await createExtensionRelayAuthClient({ token, relayUrl });

async function frame(raw) {
  let message;
  try {
    message = JSON.parse(raw);
  } catch {
    return;
  }
  if (authenticated) {
    await command(message);
  } else if (message.type === "auth.challenge") {
    out(await auth.acceptChallenge(message));
  } else if (message.type === "auth.ok") {
    await auth.acceptOk(message);
    authenticated = true;
    log("the relay accepted the key");
    const version = await send("Browser.getVersion");
    out({ type: "hello", userAgent: version.userAgent, browserVersion: version.product, extensionVersion: "stand-in", tabs: tabList() });
  } else {
    throw new Error("the relay sent " + message.type + " before it accepted the key");
  }
}

let chain = Promise.resolve();
const take = (raw) => {
  chain = chain.then(() => frame(raw)).catch((error) => {
    log("stopping:", error.message);
    quit(1);
  });
};

if (stdio) {
  out = (message) => process.stdout.write(JSON.stringify(message) + "\n");
  createInterface({ input: process.stdin }).on("line", take).on("close", () => quit(0));
  out(auth.start());
} else {
  const relay = new WebSocket(relayUrl, [EXTENSION_RELAY_V2_PROTOCOL]);
  out = (message) => relay.send(JSON.stringify(message));
  relay.addEventListener("open", () => {
    if (relay.protocol !== EXTENSION_RELAY_V2_PROTOCOL) {
      log("the relay didn't take the subprotocol", EXTENSION_RELAY_V2_PROTOCOL);
      quit(1);
    }
    log("connected to", relayUrl);
    out(auth.start());
  });
  relay.addEventListener("message", (event) => take(String(event.data)));
  relay.addEventListener("close", (event) => {
    log("the relay closed the connection", event.code, event.reason);
    quit(authenticated ? 0 : 1);
  });
  relay.addEventListener("error", () => {
    log("no connection to", relayUrl);
    quit(1);
  });
}

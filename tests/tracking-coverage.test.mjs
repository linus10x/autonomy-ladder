// Run: node tests/tracking-coverage.test.mjs
// Checks that every Autonomy Ladder page carries the Cloudflare Web Analytics beacon
// with this site's own token, and that every Calendly link carries a data-event name
// that assets/collect.js sends to the first-party collector.
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import vm from "node:vm";

const ROOT = new URL("..", import.meta.url).pathname;
const AL_TOKEN = "b777401b81214fbb969f7d7b305285e4"; // autonomy-ladder.io site token (Cloudflare rum/site_info)
const SKIP_DIRS = new Set(["sites", "node_modules", ".git", "functions", "workers", "assets", "tests", "tools"]);
const SKIP_FILES = new Set(["google19b14eb617f76771.html"]); // Search Console verification file, not a page

function htmlFiles(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) {
      if (!SKIP_DIRS.has(name)) out.push(...htmlFiles(p));
    } else if (name.endsWith(".html") && !SKIP_FILES.has(name)) {
      out.push(p);
    }
  }
  return out;
}

const pages = htmlFiles(ROOT).map((p) => [relative(ROOT, p), readFileSync(p, "utf8")]);
assert.ok(pages.length >= 24, "expected at least 24 pages, found " + pages.length);

// 1. Beacon on every page, exactly once, with the autonomy-ladder.io token, after the collector script.
const beaconRx = /<script defer src="https:\/\/static\.cloudflareinsights\.com\/beacon\.min\.js" data-cf-beacon='\{"token": "([0-9a-f]{32})"\}'><\/script>/g;
for (const [name, html] of pages) {
  const found = [...html.matchAll(beaconRx)];
  assert.equal(found.length, 1, name + ": expected one Cloudflare beacon, found " + found.length);
  assert.equal(found[0][1], AL_TOKEN, name + ": beacon token is not the autonomy-ladder.io token");
  assert.ok(html.indexOf("/assets/collect.js") < found[0].index, name + ": beacon should follow collect.js");
  assert.ok(found[0].index < html.lastIndexOf("</body>"), name + ": beacon should sit before </body>");
}

// 2. Every Calendly link has a valid data-event.
const linkRx = /<a\b[^>]*href="https:\/\/calendly\.com\/[^"]*"[^>]*>/g;
const NAME_RX = /^[a-z0-9_]{1,48}$/;
let calendly = 0;
for (const [name, html] of pages) {
  for (const [tag] of html.matchAll(linkRx)) {
    calendly++;
    const m = /data-event="([^"]*)"/.exec(tag);
    assert.ok(m, name + ": Calendly link without data-event: " + tag);
    assert.ok(NAME_RX.test(m[1]), name + ": invalid data-event " + m[1]);
  }
}
assert.ok(calendly >= 9, "expected at least 9 Calendly links, found " + calendly);

// 3. The booking names on /pricing, /services and /whitepaper reach the collector through collect.js.
{
  const SRC = readFileSync(join(ROOT, "assets/collect.js"), "utf8");
  const sent = [];
  const listeners = {};
  const document = {
    referrer: "", readyState: "complete",
    addEventListener(t, fn) { (listeners[t] = listeners[t] || []).push(fn); },
    querySelectorAll() { return []; },
    getElementById() { return null; },
  };
  const store = new Map();
  const window = {};
  Object.defineProperty(window, "sessionStorage", { get: () => ({ getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) }) });
  vm.runInNewContext(SRC, {
    window, document, location: { search: "", pathname: "/pricing" },
    navigator: { userAgent: "Mozilla/5.0", sendBeacon: (ep, blob) => (sent.push(JSON.parse(blob._t)), true) },
    Blob: class { constructor(parts) { this._t = parts.join(""); } },
    fetch: async () => ({}), URL, URLSearchParams, JSON, Date, setTimeout: (fn) => fn(),
  });
  const names = ["cta_book_pricing", "cta_book_services", "cta_book_whitepaper"];
  for (const ev of names) {
    const a = { nodeType: 1, tagName: "A", getAttribute: (k) => (k === "data-event" ? ev : k === "href" ? "https://calendly.com/kunjarbhaduri/new-meeting-1" : null), parentNode: null };
    (listeners.click || []).forEach((fn) => fn({ target: a }));
  }
  const events = sent.map((s) => s.event);
  for (const ev of names) assert.ok(events.includes(ev), ev + " not sent");
  assert.ok(sent.every((s) => s.site === "autonomy"), "site id must be autonomy");
}
console.log("tracking coverage: " + pages.length + " pages with beacon, " + calendly + " Calendly links tagged, all tests passed");

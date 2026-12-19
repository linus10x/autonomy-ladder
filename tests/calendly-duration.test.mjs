// Run: node tests/calendly-duration.test.mjs
// Checks that every Autonomy Ladder Calendly booking link points at the live 15-minute
// event, so "Book 15 minutes" copy never lands on the 30-minute generic intro call.
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname;
const BOOKING_URL = "https://calendly.com/kunjarbhaduri/new-meeting-1";
const STALE_RX = /calendly\.com\/kunjarbhaduri\/intro(?![\w-])/;
const FIFTEEN_RX = /\b(15[ -]min(ute)?s?|fifteen[ -]min(ute)?s?)\b/i;
const SKIP_DIRS = new Set(["node_modules", ".git", "tests"]);
const EXTS = [".html", ".txt", ".md", ".js", ".mjs", ".py", ".json", ".jsonc", ".xml"];

function textFiles(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) {
      if (!SKIP_DIRS.has(name)) out.push(...textFiles(p));
    } else if (EXTS.some((e) => name.endsWith(e))) {
      out.push(p);
    }
  }
  return out;
}

const files = textFiles(ROOT).map((p) => [relative(ROOT, p), readFileSync(p, "utf8")]);

// 1. The stale 30-minute intro URL appears nowhere in the site.
for (const [name, text] of files) {
  assert.ok(!STALE_RX.test(text), name + ": still links calendly.com/kunjarbhaduri/intro");
}

// 2. Every Calendly link on an HTML page is the 15-minute booking URL.
const linkRx = /<a\b[^>]*href="(https:\/\/calendly\.com\/[^"]*)"[^>]*>([\s\S]*?)<\/a>/g;
let links = 0;
let fifteen = 0;
for (const [name, text] of files) {
  if (!name.endsWith(".html")) continue;
  for (const [, href, label] of text.matchAll(linkRx)) {
    links++;
    assert.equal(href, BOOKING_URL, name + ": unexpected Calendly link " + href);
    if (FIFTEEN_RX.test(label)) fifteen++;
  }
}
assert.ok(links >= 9, "expected at least 9 Calendly links, found " + links);
assert.ok(fifteen >= 9, "expected at least 9 fifteen-minute booking CTAs, found " + fifteen);

// 3. Markdown links in llms.txt with fifteen-minute copy use the 15-minute booking URL.
const mdRx = /\[([^\]]*)\]\((https:\/\/calendly\.com\/[^)]*)\)/g;
const llms = readFileSync(join(ROOT, "llms.txt"), "utf8");
let md = 0;
for (const [, label, href] of llms.matchAll(mdRx)) {
  md++;
  if (FIFTEEN_RX.test(label)) assert.equal(href, BOOKING_URL, "llms.txt: " + label + " links " + href);
}
assert.ok(md >= 1, "llms.txt should list the booking link");

// 4. The stale-URL detector itself still fires on the old link next to fifteen-minute copy.
const sample = '<a href="https://calendly.com/kunjarbhaduri/intro">Book 15 minutes</a>';
assert.ok(STALE_RX.test(sample) && FIFTEEN_RX.test(sample));
assert.ok(!STALE_RX.test(BOOKING_URL));

console.log("calendly duration: " + links + " Calendly links (" + fifteen + " fifteen-minute CTAs) and " + md + " llms.txt link use " + BOOKING_URL + ", all tests passed");

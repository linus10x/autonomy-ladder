// Run: node tests/subscribe.test.mjs
import assert from "node:assert/strict";
import worker from "../workers/leads.js";

const kv = () => { const m = new Map(); return { m, async put(k, v) { m.set(k, v); } }; };
const good = {
  first_name: "Pat Lee",
  email_address: "pat@example.com",
  "fields[company]": "Example Bank",
  "fields[role]": "CTO",
  "fields[firm_type]": "Bank",
  "fields[source]": "services",
  success_url: "https://autonomy-ladder.io/thank-you?subscribed=1",
};

async function post(body, fetchImpl) {
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), body: String(init.body) });
    return fetchImpl(url, init);
  };
  try {
    const res = await worker.fetch(new Request("https://autonomy-ladder.io/api/subscribe", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    }), { LEADS: kv(), ASSETS: { fetch: async () => new Response("asset") } }, {});
    return { status: res.status, location: res.headers.get("location"), calls };
  } finally {
    globalThis.fetch = original;
  }
}

{
  const result = await post({}, () => { throw new Error("forwarded"); });
  assert.equal(result.status, 400);
  assert.equal(result.calls.length, 0);
}
{
  const result = await post({ ...good, email_address: "  pat@example.com" }, () => { throw new Error("forwarded"); });
  assert.equal(result.status, 400);
  assert.equal(result.calls.length, 0);
}
{
  const result = await post({ ...good, "fields[company]": "" }, () => { throw new Error("forwarded"); });
  assert.equal(result.status, 400);
  assert.equal(result.calls.length, 0);
}
{
  const result = await post(good, () => new Response(null, {
    status: 302,
    headers: { location: "https://autonomy-ladder.io/thank-you?subscribed=1" },
  }));
  assert.equal(result.status, 303);
  assert.equal(result.location, "https://autonomy-ladder.io/thank-you?subscribed=1");
  assert.equal(result.calls.length, 1);
  assert.equal(result.calls[0].url, "https://app.kit.com/forms/9506738/subscriptions");
  assert.match(result.calls[0].body, /email_address=pat%40example\.com/);
  assert.match(result.calls[0].body, /first_name=Pat(\+|%20)Lee/);
  assert.match(result.calls[0].body, /fields%5Bcompany%5D=Example(\+|%20)Bank/);
  assert.doesNotMatch(result.calls[0].body, /injected/);
}
{
  const result = await post({ ...good, "fields[injected]": "nope" }, () => new Response(null, { status: 200 }));
  assert.equal(result.status, 303);
  assert.doesNotMatch(result.calls[0].body, /injected/);
}
console.log("subscribe gate: all tests passed");

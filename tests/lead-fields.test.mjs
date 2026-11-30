// Run: node tests/lead-fields.test.mjs
import assert from "node:assert/strict";
import { validateLead, validateSubscribe } from "../shared/lead-fields.js";
import worker from "../workers/leads.js";

const good = {
  name: "Pat Lee",
  email: "Pat@Example.com",
  role: "CTO",
  firm_type: "Bank",
  company: "Example Bank",
  interest: "self-score",
};

const kv = () => { const m = new Map(); return { m, async put(k, v) { m.set(k, v); } }; };
const post = (body) => new Request("https://autonomy-ladder.io/api/leads", {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

{
  const parsed = validateLead(good);
  assert.equal(parsed.ok, true);
  assert.equal(parsed.record.email, "pat@example.com");
  assert.equal(parsed.record.name, "Pat Lee");
}

for (const body of [
  { ...good, name: "" },
  { ...good, name: "   " },
  { ...good, name: " Pat" },
  { ...good, email: "pat@example.com " },
  { ...good, email: "not-an-email" },
  { ...good, company: "" },
  { ...good, role: " " },
  { ...good, firm_type: "" },
  { ...good, interest: "" },
  { ...good, notes: " hello" },
]) {
  const parsed = validateLead(body);
  assert.equal(parsed.ok, false, JSON.stringify(body));
}

{
  const parsed = validateSubscribe({
    first_name: "Pat Lee",
    email_address: "pat@example.com",
    "fields[company]": "Example Bank",
    "fields[role]": "CTO",
    "fields[firm_type]": "Bank",
    "fields[source]": "waitlist",
    "fields[plan]": "Operator plan",
  });
  assert.equal(parsed.ok, true);
}
{
  const parsed = validateSubscribe({
    first_name: " Pat",
    email_address: "pat@example.com",
    "fields[company]": "Example Bank",
    "fields[role]": "CTO",
    "fields[firm_type]": "Bank",
    "fields[source]": "services",
  });
  assert.equal(parsed.ok, false);
  assert.match(parsed.errors.first_name, /space/);
}

{
  const env = { LEADS: kv(), LEAD_NOTIFY: { fetch: async () => { throw new Error("should not notify"); } } };
  const res = await worker.fetch(post({ email: "pat@example.com", interest: "self-score" }), env, {});
  assert.equal(res.status, 400);
  assert.equal(env.LEADS.m.size, 0);
  const payload = await res.json();
  assert.equal(payload.ok, false);
  assert.ok(payload.errors.name);
}
{
  const env = { LEADS: kv() };
  const res = await worker.fetch(post({ ...good, name: "  Pat" }), env, {});
  assert.equal(res.status, 400);
  assert.equal(env.LEADS.m.size, 0);
}
console.log("lead fields: all tests passed");

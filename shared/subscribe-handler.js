/**
 * Kit form 9506738. Validate, keep a copy when LEADS is bound, then forward.
 * A failed check returns before any request to Kit.
 */

import { clientError, validateSubscribe } from "./lead-fields.js";

export const KIT_FORM = "https://app.kit.com/forms/9506738/subscriptions";

const SUCCESS_HOSTS = new Set([
  "autonomy-ladder.io",
  "www.autonomy-ladder.io",
  "autonomy-ladder.com",
  "www.autonomy-ladder.com",
  "autonomyladder.io",
  "www.autonomyladder.io",
]);

const FORWARD_HOSTS = new Set([...SUCCESS_HOSTS, "app.kit.com", "kit.com"]);

function safeSuccess(value) {
  try {
    const url = new URL(String(value || ""));
    if (url.protocol === "https:" && SUCCESS_HOSTS.has(url.hostname)) return url.toString();
  } catch {
    // fall through
  }
  return "https://autonomy-ladder.io/thank-you?subscribed=1";
}

function safeLocation(value) {
  try {
    const url = new URL(String(value || ""), "https://autonomy-ladder.io");
    if (url.protocol === "https:" && FORWARD_HOSTS.has(url.hostname)) return url.toString();
  } catch {
    // fall through
  }
  return null;
}

async function readBody(request) {
  const ctype = request.headers.get("content-type") || "";
  if (ctype.includes("application/json")) return await request.json();
  const form = await request.formData();
  return Object.fromEntries(form.entries());
}

const FORWARD_KEYS = [
  "tags[]",
  "fields[source]",
  "fields[role]",
  "fields[firm_type]",
  "fields[company]",
  "fields[plan]",
  "fields[claimed_level]",
  "fields[diagnostic_started]",
  "fields[diagnostic_completed]",
  "fields[scored_level]",
  "fields[scored_tier]",
];

function forwardBody(data, record) {
  const params = new URLSearchParams();
  params.set("email_address", record.email);
  params.set("first_name", record.name);
  params.set("fields[company]", record.company);
  params.set("fields[role]", record.role);
  params.set("fields[firm_type]", record.firm_type);
  params.set("success_url", safeSuccess(data.success_url));
  for (const key of FORWARD_KEYS) {
    if (params.has(key)) continue;
    const value = data[key];
    if (value == null || value === "") continue;
    params.append(key, String(value));
  }
  return params;
}

export async function handleSubscribe(request, env) {
  const ctype = request.headers.get("content-type") || "";
  const wantsJson = ctype.includes("application/json");
  let data;
  try {
    data = await readBody(request);
  } catch {
    return clientError(400, "Could not read the form.", {}, wantsJson);
  }

  const parsed = validateSubscribe(data);
  if (!parsed.ok) return clientError(400, Object.values(parsed.errors)[0], parsed.errors, wantsJson);

  const id = crypto.randomUUID();
  const record = {
    id,
    created_at: new Date().toISOString(),
    ...parsed.record,
    plan: data["fields[plan]"] || "",
    claimed_level: data["fields[claimed_level]"] || "",
  };
  if (env && env.LEADS) {
    try {
      await env.LEADS.put(`signup:${id}`, JSON.stringify(record), {
        metadata: { source: record.source || "kit", created_at: record.created_at },
      });
    } catch {
      // Kit still receives the validated fields. Storage is a copy.
    }
  }

  let kitRes;
  try {
    kitRes = await fetch(KIT_FORM, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded; charset=utf-8" },
      body: forwardBody(data, parsed.record),
      redirect: "manual",
    });
  } catch {
    return clientError(502, "Could not reach the signup service.", {}, wantsJson);
  }

  if (kitRes.status >= 300 && kitRes.status < 400) {
    const loc = safeLocation(kitRes.headers.get("location"));
    if (loc) return Response.redirect(loc, 303);
  }
  if (kitRes.ok || (kitRes.status >= 300 && kitRes.status < 400)) {
    return Response.redirect(safeSuccess(data.success_url), 303);
  }
  return clientError(502, "The signup service did not accept the form.", {}, wantsJson);
}

/**
 * Worker entry: POST /api/leads → KV LEADS; POST /api/subscribe → Kit after checks.
 * Alias hosts are served from sites/ by Host. Form posts keep the 303 to /thank-you;
 * JSON posts return 200 {ok,id}.
 */

import { clientError, validateLead } from "../shared/lead-fields.js";
import { handleSubscribe } from "../shared/subscribe-handler.js";
import { serveStatic } from "../shared/host-route.js";

function bad(status, message) {
  return new Response(JSON.stringify({ ok: false, error: message }), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

function okRedirect(id) {
  return new Response(null, {
    status: 303,
    headers: {
      Location: `/thank-you?lead=${encodeURIComponent(id)}`,
      "cache-control": "no-store",
    },
  });
}

function okJson(id) {
  return new Response(JSON.stringify({ ok: true, id }), {
    status: 200,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

// After a lead is stored, ask the internal lead-notify Worker (desk-ops
// systems/lead-notify) to email the owner. Storage stays the source of truth:
// a missing binding or a failed notification never changes the response.
export function notifyOwner(env, ctx, record) {
  const svc = env && env.LEAD_NOTIFY;
  if (!svc || typeof svc.fetch !== "function") return false;
  const p = svc
    .fetch("https://lead-notify/", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        site: "autonomy-ladder.io",
        kind: "governance inquiry",
        id: record.id,
        created_at: record.created_at,
        fields: {
          name: record.name,
          email: record.email,
          company: record.company,
          role: record.role,
          firm_type: record.firm_type,
          interest: record.interest,
          notes: record.notes,
          source: record.source,
        },
      }),
    })
    .catch(() => null);
  if (ctx && typeof ctx.waitUntil === "function") ctx.waitUntil(p);
  return true;
}

const MIN_FILL_MS = 3000; // a person can't fill this in and submit faster
const SPAM_TTL_S = 60 * 60 * 24 * 30;

/**
 * Spam screen (no external service). Returns reasons a submission looks
 * automated ([] = looks human). Hard: honeypot `website` filled, or submitted
 * under MIN_FILL_MS after page load (`ts`). Soft, spam only when both fire:
 * notes have letters but none Latin; the name field is one CamelCase token
 * ("RobertLot"). A missing timestamp (no JavaScript) never counts.
 * Suspected spam gets the normal success response, is kept as spam:<id>
 * (30-day TTL, metadata spam=1) and never reaches LEAD_NOTIFY.
 */
export function spamReasons(data, now = Date.now()) {
  const hard = [];
  if (String(data.website || "").trim() !== "") hard.push("honeypot");
  const ts = Number(data.ts);
  if (Number.isFinite(ts) && ts > 0 && now - ts >= 0 && now - ts < MIN_FILL_MS) {
    hard.push("too_fast");
  }
  if (hard.length) return hard;
  const soft = [];
  const notes = String(data.notes || "");
  if (/\p{L}/u.test(notes) && !/\p{Script=Latin}/u.test(notes)) soft.push("non_latin_notes");
  if (/^[A-Z][a-z]+[A-Z][a-z]+$/.test(String(data.name || "").trim())) soft.push("camelcase_name");
  return soft.length >= 2 ? soft : [];
}

async function keepSpam(env, record, reasons, metaKey) {
  try {
    if (env && env.LEADS) {
      await env.LEADS.put(`spam:${record.id}`, JSON.stringify({ ...record, spam: 1, reasons }), {
        expirationTtl: SPAM_TTL_S,
        metadata: { [metaKey]: record[metaKey], created_at: record.created_at, spam: 1, reasons: reasons.join(",") },
      });
    }
  } catch {
    // best-effort; the bot still gets the normal response
  }
}

export async function handleLeads(request, env, ctx) {
  const ctype = request.headers.get("content-type") || "";
  const wantsJson = ctype.includes("application/json");
  let data;
  try {
    if (wantsJson) {
      data = await request.json();
    } else {
      const form = await request.formData();
      data = Object.fromEntries(form.entries());
    }
  } catch {
    return bad(400, "Could not read the form.");
  }

  const parsed = validateLead(data);
  if (!parsed.ok) return clientError(400, Object.values(parsed.errors)[0], parsed.errors, wantsJson);
  const { name, email, role, firm_type, company, interest, notes, source } = parsed.record;

  const id = crypto.randomUUID();
  const created_at = new Date().toISOString();
  const record = {
    id,
    created_at,
    name,
    email,
    company,
    role,
    firm_type,
    interest,
    notes,
    source,
  };

  const reasons = spamReasons(data);
  if (reasons.length) {
    await keepSpam(env, record, reasons, "interest");
    return wantsJson ? okJson(id) : okRedirect(id);
  }

  try {
    if (env.LEADS) {
      await env.LEADS.put(`lead:${id}`, JSON.stringify(record), {
        metadata: { interest, created_at },
      });
      notifyOwner(env, ctx, record);
      return wantsJson ? okJson(id) : okRedirect(id);
    }
    if (env.DB) {
      await env.DB.prepare(
        `INSERT INTO leads (id, created_at, name, email, company, role, firm_type, interest, notes, source)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
        .bind(
          id,
          created_at,
          name,
          email,
          company,
          role,
          firm_type,
          interest,
          notes,
          source,
        )
        .run();
      notifyOwner(env, ctx, record);
      return wantsJson ? okJson(id) : okRedirect(id);
    }
  } catch {
    return bad(500, "Could not store the lead.");
  }

  return bad(
    503,
    "Lead storage is not configured yet. Use the waitlist form or email kunjar@northtexascapitalinvestments.com.",
  );
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/api/leads" || url.pathname === "/api/subscribe") {
      if (request.method !== "POST") return bad(405, "POST a form to this URL.");
      if (url.pathname === "/api/subscribe") return handleSubscribe(request, env);
      return handleLeads(request, env, ctx);
    }
    return serveStatic(request, env);
  },
};

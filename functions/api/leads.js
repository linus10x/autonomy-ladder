/**
 * POST /api/leads — store a conversion lead. No email is sent from this handler.
 *
 * Bindings (Cloudflare Pages):
 *   LEADS — KV namespace (preferred)
 *   DB    — D1 with table `leads` (optional; the insert includes `company`)
 *
 * Kit waitlist forms post to /api/subscribe, which checks the same required
 * fields before forwarding. If neither binding is set, this path returns 503.
 */

import { clientError, validateLead } from "../../shared/lead-fields.js";

function bad(status, message) {
  return new Response(JSON.stringify({ ok: false, error: message }), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

function ok(id) {
  return new Response(null, {
    status: 303,
    headers: {
      Location: `/thank-you?lead=${encodeURIComponent(id)}`,
      "cache-control": "no-store",
    },
  });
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

export async function onRequestPost(context) {
  const { request, env } = context;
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
    return clientError(400, "Could not read the form.", {}, wantsJson);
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
    return ok(id);
  }

  try {
    if (env.LEADS) {
      await env.LEADS.put(`lead:${id}`, JSON.stringify(record), {
        metadata: { interest, created_at },
      });
      return ok(id);
    }
    if (env.DB) {
      await env.DB.prepare(
        `INSERT INTO leads (id, created_at, name, email, company, role, firm_type, interest, notes, source)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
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
          source
        )
        .run();
      return ok(id);
    }
  } catch {
    return bad(500, "Could not store the lead.");
  }

  return bad(
    503,
    "Lead storage is not configured yet. Use the waitlist form or email kunjar@northtexascapitalinvestments.com."
  );
}

export async function onRequestGet() {
  return bad(405, "POST a lead to this URL.");
}

/**
 * Required-field checks for every lead form.
 * Empty values and values with leading or trailing whitespace are rejected.
 * Callers must not trim-and-accept, and must not forward a failed result.
 */

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
// At least one letter, and no whitespace at either end.
export const TEXT_RE = /^(?=\S)(?=.*\S$)(?=.*\p{L}).+$/u;
// Optional notes: no whitespace at either end. Empty is handled by the caller.
export const PAD_RE = /^(?=\S)(?=.*\S$).+$/u;

export const LIMITS = {
  name: 120,
  email: 120,
  role: 80,
  firm_type: 80,
  company: 120,
  interest: 80,
  notes: 1000,
  source: 40,
  plan: 80,
  claimed_level: 80,
};

export const LEAD_INTERESTS = new Set([
  "self-score",
  "libraries",
  "builder",
  "operator",
  "services",
  "unsure",
]);

const PLACEHOLDER_ROLE = new Set(["Other", "Select", "Select…", "Select..."]);
const PLACEHOLDER_FIRM = new Set(["Other regulated", "Select", "Select…", "Select..."]);

export function checkField(raw, spec) {
  const label = spec.label;
  if (raw == null || raw === "") {
    return spec.required ? `${label} is required.` : null;
  }
  const value = String(raw);
  if (value !== value.trim()) {
    return `${label} cannot start or end with a space.`;
  }
  if (spec.max && value.length > spec.max) {
    return `${label} is too long.`;
  }
  if (spec.pattern && !spec.pattern.test(value)) {
    return `${label} looks invalid.`;
  }
  return null;
}

function take(data, errors, key, label, spec) {
  const raw = data[key];
  const err = checkField(raw, { label, ...spec });
  if (err) {
    errors[key] = err;
    return "";
  }
  if (raw == null || raw === "") return "";
  return String(raw);
}

export function validateLead(data) {
  const errors = {};
  const name = take(data, errors, "name", "Name", { required: true, max: LIMITS.name, pattern: TEXT_RE });
  let email = take(data, errors, "email", "Email", { required: true, max: LIMITS.email, pattern: EMAIL_RE });
  if (email) email = email.toLowerCase();
  const role = take(data, errors, "role", "Role", { required: true, max: LIMITS.role, pattern: TEXT_RE });
  const firm_type = take(data, errors, "firm_type", "Firm type", { required: true, max: LIMITS.firm_type, pattern: TEXT_RE });
  const company = take(data, errors, "company", "Company", { required: true, max: LIMITS.company, pattern: TEXT_RE });
  const interest = take(data, errors, "interest", "Interest", {
    required: true,
    max: LIMITS.interest,
    pattern: /^[a-z0-9-]+$/,
  });
  if (!errors.interest && interest && !LEAD_INTERESTS.has(interest)) {
    errors.interest = "Unknown interest.";
  }
  if (!errors.role && PLACEHOLDER_ROLE.has(role)) errors.role = "Role needs a specific answer.";
  if (!errors.firm_type && PLACEHOLDER_FIRM.has(firm_type)) {
    errors.firm_type = "Firm type needs a specific answer.";
  }

  let notes = "";
  if (data.notes != null && String(data.notes) !== "") {
    const err = checkField(data.notes, { label: "Notes", required: true, max: LIMITS.notes, pattern: PAD_RE });
    if (err) errors.notes = err;
    else notes = String(data.notes);
  }

  let source = "leads";
  if (data.source != null && String(data.source) !== "") {
    const err = checkField(data.source, { label: "Source", required: true, max: LIMITS.source, pattern: /^[a-z0-9_-]+$/ });
    if (err) errors.source = err;
    else source = String(data.source);
  }

  return {
    ok: Object.keys(errors).length === 0,
    errors,
    record: { name, email, role, firm_type, company, interest, notes, source },
  };
}

function optionalKitField(data, errors, key, label, max) {
  if (data[key] == null || data[key] === "") return;
  const err = checkField(data[key], { label, required: true, max, pattern: PAD_RE });
  if (err) errors[key] = err;
}

export function validateSubscribe(data) {
  const errors = {};
  const name = take(data, errors, "first_name", "Name", { required: true, max: LIMITS.name, pattern: TEXT_RE });
  let email = take(data, errors, "email_address", "Email", { required: true, max: LIMITS.email, pattern: EMAIL_RE });
  if (email) email = email.toLowerCase();
  const role = take(data, errors, "fields[role]", "Role", { required: true, max: LIMITS.role, pattern: TEXT_RE });
  const firm = take(data, errors, "fields[firm_type]", "Firm type", { required: true, max: LIMITS.firm_type, pattern: TEXT_RE });
  const company = take(data, errors, "fields[company]", "Company", { required: true, max: LIMITS.company, pattern: TEXT_RE });
  if (!errors["fields[role]"] && PLACEHOLDER_ROLE.has(role)) {
    errors["fields[role]"] = "Role needs a specific answer.";
  }
  if (!errors["fields[firm_type]"] && PLACEHOLDER_FIRM.has(firm)) {
    errors["fields[firm_type]"] = "Firm type needs a specific answer.";
  }

  const source = data["fields[source]"] == null ? "" : String(data["fields[source]"]);
  if (source !== "" && source !== source.trim()) {
    errors["fields[source]"] = "Source cannot start or end with a space.";
  } else if (source === "waitlist") {
    take(data, errors, "fields[plan]", "Plan", { required: true, max: LIMITS.plan, pattern: TEXT_RE });
  } else if (source === "assessment") {
    take(data, errors, "fields[claimed_level]", "Level you claim", {
      required: true,
      max: LIMITS.claimed_level,
      pattern: TEXT_RE,
    });
  } else if (source !== "" && source !== "services" && source !== "waitlist" && source !== "assessment") {
    const err = checkField(source, { label: "Source", required: true, max: LIMITS.source, pattern: /^[a-z0-9_-]+$/ });
    if (err) errors["fields[source]"] = err;
  }

  optionalKitField(data, errors, "fields[diagnostic_started]", "Diagnostic started", 40);
  optionalKitField(data, errors, "fields[diagnostic_completed]", "Diagnostic completed", 40);
  optionalKitField(data, errors, "fields[scored_level]", "Scored level", 40);
  optionalKitField(data, errors, "fields[scored_tier]", "Scored tier", 40);
  optionalKitField(data, errors, "tags[]", "Tag", 40);

  return {
    ok: Object.keys(errors).length === 0,
    errors,
    record: { name, email, role, firm_type: firm, company, source },
  };
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]
  ));
}

export function clientError(status, message, errors, wantsJson) {
  const payload = { ok: false, error: message, errors: errors || {} };
  if (wantsJson) {
    return new Response(JSON.stringify(payload), {
      status,
      headers: {
        "content-type": "application/json; charset=utf-8",
        "cache-control": "no-store",
      },
    });
  }
  const items = Object.values(payload.errors).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  const html = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Check the form</title></head><body><h1>Check the form</h1><p>${escapeHtml(message)}</p><ul>${items}</ul><p>Use the back button to correct the fields. Nothing was saved.</p></body></html>`;
  return new Response(html, {
    status,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

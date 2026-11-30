import { handleSubscribe } from "../../shared/subscribe-handler.js";

export function onRequestPost(context) {
  return handleSubscribe(context.request, context.env);
}

export function onRequestGet() {
  return new Response(JSON.stringify({ ok: false, error: "POST a form to this URL." }), {
    status: 405,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

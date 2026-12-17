import { serveStatic } from "../shared/host-route.js";

export async function onRequest(context) {
  const url = new URL(context.request.url);
  if (url.pathname === "/api/leads" || url.pathname === "/api/subscribe") {
    return context.next();
  }
  return serveStatic(context.request, context.env);
}

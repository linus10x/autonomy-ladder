/**
 * Host routing for the two standalone alias sites.
 * autonomy-ladder.io keeps the repo root. The alias hosts never 301 to it.
 */

export const ALIAS_ROOTS = {
  "autonomy-ladder.com": "/sites/autonomy-ladder.com",
  "www.autonomy-ladder.com": "/sites/autonomy-ladder.com",
  "autonomyladder.io": "/sites/autonomyladder.io",
  "www.autonomyladder.io": "/sites/autonomyladder.io",
};

const SHARED_ASSET = /^\/assets\/|^\/favicon\.ico$|^\/apple-touch-icon\.png$/;

export function routeRequest(url) {
  const host = String(url.hostname || "").toLowerCase();
  const prefix = ALIAS_ROOTS[host] || null;
  const path = url.pathname || "/";
  if (path === "/api/leads" || path === "/api/subscribe") return { kind: "api" };
  if (!prefix) {
    if (path === "/sites" || path.startsWith("/sites/")) return { kind: "not-found" };
    return { kind: "passthrough" };
  }
  if (path.includes("..")) return { kind: "not-found" };
  let assetPath = path;
  if (assetPath.length > 1 && assetPath.endsWith("/")) assetPath = assetPath.slice(0, -1);
  if (assetPath === "/") assetPath = "/index.html";
  return {
    kind: "alias",
    path: prefix + assetPath,
    sharedFallback: SHARED_ASSET.test(assetPath) ? assetPath : null,
  };
}

export function notFound() {
  return new Response("Not found", {
    status: 404,
    headers: {
      "content-type": "text/plain; charset=utf-8",
      "cache-control": "no-store",
      "x-robots-tag": "noindex",
    },
  });
}

export async function serveStatic(request, env) {
  const route = routeRequest(new URL(request.url));
  if (route.kind === "not-found") return notFound();
  if (route.kind !== "alias") return env.ASSETS.fetch(request);
  const rewritten = new URL(request.url);
  rewritten.pathname = route.path;
  const res = await env.ASSETS.fetch(new Request(rewritten, request));
  if (res.status === 404 && route.sharedFallback) {
    const shared = new URL(request.url);
    shared.pathname = route.sharedFallback;
    return env.ASSETS.fetch(new Request(shared, request));
  }
  return res;
}

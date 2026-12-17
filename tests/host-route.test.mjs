// Run: node tests/host-route.test.mjs
import assert from "node:assert/strict";
import worker from "../workers/leads.js";
import { routeRequest } from "../shared/host-route.js";

assert.deepEqual(routeRequest(new URL("https://autonomy-ladder.io/pricing")).kind, "passthrough");
assert.equal(routeRequest(new URL("https://autonomy-ladder.io/sites/autonomy-ladder.com/")).kind, "not-found");
assert.equal(routeRequest(new URL("https://autonomy-ladder.com/")).path, "/sites/autonomy-ladder.com/index.html");
assert.equal(routeRequest(new URL("https://www.autonomyladder.io/robots.txt")).path, "/sites/autonomyladder.io/robots.txt");
assert.equal(routeRequest(new URL("https://autonomy-ladder.com/api/subscribe")).kind, "api");

const seen = [];
const env = {
  ASSETS: {
    fetch: async (req) => {
      const path = new URL(req.url).pathname;
      seen.push(path);
      if (path.startsWith("/sites/") && path.includes("/assets/")) return new Response("missing", { status: 404 });
      return new Response("ok", { status: 200, headers: { "content-type": "text/html" } });
    },
  },
};

{
  seen.length = 0;
  const res = await worker.fetch(new Request("https://autonomy-ladder.com/"), env, {});
  assert.equal(res.status, 200);
  assert.deepEqual(seen, ["/sites/autonomy-ladder.com/index.html"]);
}
{
  seen.length = 0;
  const res = await worker.fetch(new Request("https://autonomyladder.io/sitemap.xml"), env, {});
  assert.equal(res.status, 200);
  assert.deepEqual(seen, ["/sites/autonomyladder.io/sitemap.xml"]);
}
{
  seen.length = 0;
  const res = await worker.fetch(new Request("https://autonomy-ladder.com/assets/site.css"), env, {});
  assert.equal(res.status, 200);
  assert.deepEqual(seen, ["/sites/autonomy-ladder.com/assets/site.css", "/assets/site.css"]);
}
{
  seen.length = 0;
  const res = await worker.fetch(new Request("https://autonomy-ladder.io/sites/autonomy-ladder.com/"), env, {});
  assert.equal(res.status, 404);
  assert.equal(seen.length, 0);
  assert.equal(res.headers.get("x-robots-tag"), "noindex");
}
{
  seen.length = 0;
  const res = await worker.fetch(new Request("https://autonomy-ladder.io/pricing"), env, {});
  assert.equal(res.status, 200);
  assert.deepEqual(seen, ["/pricing"]);
}
console.log("host routing: all tests passed");

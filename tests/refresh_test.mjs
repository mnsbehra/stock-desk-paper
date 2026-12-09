// Run by tests/test_refresh.py. Checks functions/api/refresh.js (with the auth middleware in front) using a fake GitHub.
// Each scenario loads fresh module copies, so the in-isolate public guard starts at zero.
import { readFileSync } from "node:fs";
let n = 0;
const load = async (f) => import("data:text/javascript," + encodeURIComponent(readFileSync(new URL("../functions/" + f, import.meta.url), "utf8") + `\n// ${n++}`));
const fresh = async () => ({ mw: (await load("_middleware.js")).onRequest, api: (await load("api/refresh.js")).onRequest });
const b64 = (s) => Buffer.from(s, "utf8").toString("base64");
let runs = [], dispatched = 0, bodies = [];
globalThis.fetch = async (url, init = {}) => {
  if (url.endsWith("/dispatches")) { dispatched++; bodies.push(JSON.parse(init.body)); return new Response(JSON.stringify({ workflow_run_id: 42 }), { status: 200 }); }
  if (url.includes("/runs/42")) return new Response(JSON.stringify({ id: 42, status: "queued", created_at: new Date().toISOString() }));
  return new Response(JSON.stringify({ workflow_runs: runs }));
};
let M = await fresh();
async function call(env, method, user, pw, headers = {}, path = "/api/refresh", body) {
  const h = { ...headers, ...(user ? { Authorization: "Basic " + b64(`${user}:${pw}`) } : {}) };
  const request = new Request("https://x.test" + path, { method, headers: h, body });
  const ctx = { request, env, data: {} };
  ctx.next = () => M.api(ctx);
  return M.mw(ctx);
}
const base = { DASHBOARD_PASSWORD: "o" }, env = { ...base, GH_DISPATCH_TOKEN: "t" };
const own = { "X-Refresh": "1", Origin: "https://x.test", "Sec-Fetch-Site": "same-origin" };
const old = new Date(Date.now() - 3600e3).toISOString(), mago = (m) => new Date(Date.now() - m * 60e3).toISOString();
const checks = [];
// ---- owner flow (unchanged)
checks.push(["old guest login cannot GET", (await call(env, "GET", "guest", "g")).status === 401]);
checks.push(["no login GET 401", (await call(env, "GET", null, null)).status === 401]);
checks.push(["not configured 503", (await call(base, "GET", "laxmi", "o")).status === 503]);
checks.push(["owner cross-site 403", (await call(env, "POST", "laxmi", "o", { ...own, Origin: "https://evil.test" })).status === 403]);
checks.push(["owner no header 403", (await call(env, "POST", "laxmi", "o", { Origin: "https://x.test" })).status === 403]);
runs = [{ id: 1, status: "in_progress", created_at: old }];
checks.push(["owner busy 409", (await call(env, "POST", "laxmi", "o", own)).status === 409 && dispatched === 0]);
runs = [{ id: 2, status: "completed", conclusion: "success", created_at: mago(1) }];
checks.push(["owner cooldown 409", (await call(env, "POST", "laxmi", "o", own)).status === 409 && dispatched === 0]);
runs = [{ id: 3, status: "completed", conclusion: "success", created_at: mago(5) }];
let r = await call(env, "POST", "laxmi", "o", own), j = await r.json();
checks.push(["owner dispatch 202 after 5 min (bypasses the public 15 min)", r.status === 202 && j.id === 42 && dispatched === 1]);
const g = await (await call(env, "GET", "laxmi", "o", {}, "/api/refresh?id=42")).json();
checks.push(["owner status by id", g.run.id === 42 && !JSON.stringify(g).includes('"t"')]);
checks.push(["owner bad id 400", (await call(env, "GET", "laxmi", "o", {}, "/api/refresh?id=1;x")).status === 400]);
// ---- public (no login) flow
M = await fresh(); dispatched = 0; bodies = [];
const pub = { "X-Refresh": "1", Origin: "https://x.test", "Sec-Fetch-Site": "same-origin" };
runs = [{ id: 4, status: "completed", conclusion: "success", created_at: mago(16) }];
checks.push(["public cross-origin 403", (await call(env, "POST", null, null, { ...pub, Origin: "https://evil.test" })).status === 403 && dispatched === 0]);
checks.push(["public cross-site fetch 403", (await call(env, "POST", null, null, { ...pub, "Sec-Fetch-Site": "cross-site" })).status === 403 && dispatched === 0]);
checks.push(["public without X-Refresh (link/form/crawler) 403", (await call(env, "POST", null, null, { Origin: "https://x.test" })).status === 403 && dispatched === 0]);
checks.push(["public with no Origin and no Referer 403", (await call(env, "POST", null, null, { "X-Refresh": "1" })).status === 403 && dispatched === 0]);
checks.push(["public GET 401", (await call(env, "GET", null, null, pub)).status === 401]);
runs = [{ id: 5, status: "completed", conclusion: "success", created_at: mago(6) }];
r = await call(env, "POST", null, null, pub); j = await r.json();
checks.push(["public within 15 min refused", r.status === 409 && /ran 6 min ago, try again in 9 min/.test(j.message) && !j.run && dispatched === 0]);
runs = [{ id: 6, status: "in_progress", created_at: mago(20) }];
r = await call(env, "POST", null, null, pub); j = await r.json();
checks.push(["public while a run is in progress refused", r.status === 409 && /running now/.test(j.message) && dispatched === 0]);
runs = [{ id: 4, status: "completed", conclusion: "success", created_at: mago(16) }];
r = await call(env, "POST", null, null, { "X-Refresh": "1", Referer: "https://x.test/guest/" }, "/api/refresh?ref=evil&alerts=false", JSON.stringify({ ref: "evil", inputs: { alerts: "false", x: 1 } }));
j = await r.json();
checks.push(["public POST works with no recent run", r.status === 202 && /about 4 minutes/.test(j.message) && dispatched === 1]);
checks.push(["public cannot change ref or inputs", bodies.every((b) => b.ref === "main" && JSON.stringify(b.inputs) === '{"alerts":"true"}')]);
r = await call(env, "POST", null, null, pub); j = await r.json();
checks.push(["second public POST right after is refused", r.status === 409 && /try again in 15 min/.test(j.message) && dispatched === 1]);
const bad = checks.filter(([, ok]) => !ok).map(([n]) => n);
if (bad.length) { console.error("FAIL " + bad.join(", ")); process.exit(1); }
console.log("OK " + checks.length);

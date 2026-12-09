// Run by tests/test_middleware.py (node >= 18). Loads functions/_middleware.js: public guest page, owner-only everything else.
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("../functions/_middleware.js", import.meta.url), "utf8");
const { onRequest } = await import("data:text/javascript," + encodeURIComponent(src));
const env = { DASHBOARD_PASSWORD: "pässwörd-€-ok" };
const b64 = (s) => Buffer.from(s, "utf8").toString("base64");
async function call(path, user, pw, e = env) {
  const headers = user ? { Authorization: "Basic " + b64(`${user}:${pw}`) } : {};
  return onRequest({ request: new Request("https://x.test" + path, { headers }), env: e, next: async () => new Response("SITE", { status: 200 }) });
}
const loc = (r) => r.headers.get("Location");
const anon = await call("/", null, null);
const checks = [
  ["owner non-ASCII ok", (await call("/", "laxmi", env.DASHBOARD_PASSWORD)).status === 200],
  ["owner wrong pw", (await call("/index.html", "laxmi", "passwoerd-€-ok")).status === 401],
  ["owner latin1-mangled pw rejected", (await call("/index.html", "laxmi", "pÃ¤sswÃ¶rd-â‚¬-ok")).status === 401],
  ["public root goes to the guest page, no prompt", anon.status === 302 && loc(anon) === "/guest/" && !anon.headers.get("WWW-Authenticate")],
  ["public guest page", (await call("/guest/", null, null)).status === 200],
  ["public guest chart", (await call("/guest/market.png", null, null)).status === 200],
  ["guest page public even without the secret", (await call("/guest/", null, null, {})).status === 200],
  ...["/index.html", "/holdings.png", "/longterm.png", "/heartbeat.json", "/results.json", "/api/refresh", "/rule200.png"].map((p) => [`owner path ${p} needs login`, null, p]),
  ["traversal out of /guest/ needs login", (await call("/guest/%2e%2e/index.html", null, null)).status === 401],
  ["old guest account gone", (await call("/index.html", "guest", "anything")).status === 401],
  ["owner path fails closed without secret", (await call("/index.html", "laxmi", "x", {})).status === 500],
];
for (const c of checks) if (c[1] === null) { const r = await call(c[2], null, null); c[1] = r.status === 401 && !!r.headers.get("WWW-Authenticate"); }
const lg = await call("/login", null, null), lo = await call("/login", "laxmi", env.DASHBOARD_PASSWORD);
checks.push(["login prompts", lg.status === 401 && !!lg.headers.get("WWW-Authenticate")], ["login ok goes to owner page", lo.status === 302 && loc(lo) === "/"]);
checks.push(["logout public 401 page", (await call("/logout", null, null)).status === 401]);
const bad = checks.filter(([, ok]) => !ok).map(([n]) => n);
if (bad.length) { console.error("FAIL " + bad.join(", ")); process.exit(1); }
console.log("OK " + checks.length);

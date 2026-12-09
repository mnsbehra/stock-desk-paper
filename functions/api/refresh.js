// /api/refresh: "Refresh now" on the owner page and on the public guest page. functions/_middleware.js runs first:
//  - owner login (ctx.data.owner === true): GET = run status (latest or ?id=), POST = dispatch, 3-minute cooldown (the
//    owner does not wait for the public 15-minute cooldown).
//  - no login: only POST reaches this (GET is 401 in the middleware). Same-origin only (Origin or Referer of this site,
//    Sec-Fetch-Site same-origin if sent, X-Refresh: 1 header, which a plain link, form or crawler cannot send), and a
//    global cooldown: refused while any stock-desk.yml run is queued/running or one was created in the last 15 minutes
//    (checked on GitHub with the existing token; no KV, nothing to pay for).
//  - Both always dispatch stock-desk.yml on main with the fixed input alerts=true (the same run as the owner's button,
//    so alerts are never swallowed); nothing from the request body, query or headers changes the workflow, ref or inputs.
//  - Needs Pages secret GH_DISPATCH_TOKEN (fine-grained PAT, Actions read+write on elaxmis/stock-desk only); without it
//    the answer is 503 "not configured". Never returns secrets.
const API = "https://api.github.com/repos/elaxmis/stock-desk/actions";
const WF = "stock-desk.yml";
const COOLDOWN_MS = 3 * 60 * 1000;          // owner
const PUBLIC_COOLDOWN_MS = 15 * 60 * 1000;  // public guest page: at most one dispatch per 15 minutes
const DISPATCH = { ref: "main", inputs: { alerts: "true" } };   // fixed: the only run this endpoint can start
let lastPublic = 0;   // same-isolate guard against a burst of public POSTs before GitHub lists the new run
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

function gh(env, path, init = {}) {
  return fetch(API + path, { ...init, headers: { Authorization: "Bearer " + env.GH_DISPATCH_TOKEN, Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "stock-desk-refresh", ...(init.headers || {}) } });
}
const pick = (r) => r && { id: r.id, status: r.status, conclusion: r.conclusion, event: r.event, created_at: r.created_at,
  updated_at: r.updated_at, run_started_at: r.run_started_at, html_url: r.html_url };

async function latest(env) {
  const r = await gh(env, `/workflows/${WF}/runs?per_page=5`);
  if (!r.ok) throw new Error("GitHub " + r.status);
  return (await r.json()).workflow_runs || [];
}

export async function onRequest(ctx) {
  const { request: req, env } = ctx;
  if (!env.GH_DISPATCH_TOKEN) return json({ error: "not_configured", message: "Refresh button not configured yet (Pages secret GH_DISPATCH_TOKEN missing)." }, 503);
  try {
    if (req.method === "GET") {
      if (!(ctx.data && ctx.data.owner === true)) return json({ error: "login" }, 401);
      const id = new URL(req.url).searchParams.get("id");
      if (id) {
        if (!/^\d{1,20}$/.test(id)) return json({ error: "bad_id" }, 400);
        const r = await gh(env, `/runs/${id}`);
        if (!r.ok) return json({ error: "github", status: r.status }, 502);
        return json({ run: pick(await r.json()) });
      }
      return json({ run: pick((await latest(env))[0]) });
    }
    if (req.method !== "POST") return json({ error: "method" }, 405);
    const owner = !!(ctx.data && ctx.data.owner === true);
    // Same-origin only: a cross-site form or a link must not be able to start runs.
    const self = new URL(req.url).origin, origin = req.headers.get("Origin"), site = req.headers.get("Sec-Fetch-Site"), ref = req.headers.get("Referer");
    const sameRef = !!ref && (ref === self || ref.startsWith(self + "/"));
    if ((origin && origin !== self) || (site && site !== "same-origin") || req.headers.get("X-Refresh") !== "1" || (!owner && !origin && !sameRef))
      return json({ error: "forbidden", message: "Refresh must come from the dashboard page." }, 403);
    const runs = await latest(env), now = Date.now(), cd = owner ? COOLDOWN_MS : PUBLIC_COOLDOWN_MS;
    const mins = (ms) => Math.max(1, Math.ceil(ms / 60000));
    if (!owner && now - lastPublic < cd) return json({ error: "busy", message: `A refresh ran ${Math.floor((now - lastPublic) / 60000)} min ago, try again in ${mins(cd - (now - lastPublic))} min.` }, 409);
    const busy = runs.find((r) => r.status !== "completed" || now - Date.parse(r.created_at) < cd);
    if (busy) {
      const ago = now - Date.parse(busy.created_at), running = busy.status !== "completed";
      const msg = owner ? (running ? "A run is already " + busy.status.replace("_", " ") + "." : "A run started less than 3 minutes ago.")
        : (running ? `A refresh is running now (started ${Math.floor(ago / 60000)} min ago); the page updates when it finishes. Try again in ${mins(Math.max(cd - ago, 5 * 60000))} min.`
                   : `A refresh ran ${Math.floor(ago / 60000)} min ago, try again in ${mins(cd - ago)} min.`);
      return json(owner ? { error: "busy", message: msg, run: pick(busy) } : { error: "busy", message: msg }, 409);
    }
    if (!owner) lastPublic = now;
    const send = (extra) => gh(env, `/workflows/${WF}/dispatches`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...DISPATCH, ...extra }) });
    let d = await send({ return_run_details: true });
    if (d.status === 422) d = await send({});   // older API without run details
    if (!d.ok && d.status !== 204) return json({ error: "github", status: d.status, message: "GitHub refused the run (" + d.status + ")." }, 502);
    let id = null;
    try { id = (await d.json()).workflow_run_id || null; } catch { /* 204: no body */ }
    if (!owner) return json({ started: true, message: "Started, the page updates in about 4 minutes." }, 202);
    return json({ started: true, id, at: new Date(now).toISOString() }, 202);
  } catch (e) {
    return json({ error: "github", message: String(e.message || e) }, 502);
  }
}

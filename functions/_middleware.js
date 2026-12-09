// Public guest view + owner-only everything else (owner, 9 Dec 2026: "guest is public no login, I can login and check my data").
//  - PUBLIC, no login, no password prompt: "/" without owner credentials (302 to /guest/), /guest and /guest/* (the guest
//    page and its charts: no holdings, sizes or long-term, leak-checked by s3_dashboard.py), and /logout.
//  - OWNER (HTTP Basic Auth, user laxmi, Pages secret DASHBOARD_PASSWORD): every other path, i.e. the owner page
//    (/index.html, also "/" when the browser sends the owner login), its charts (holdings.png, longterm.png, ...),
//    heartbeat.json and /api/refresh. Without valid owner credentials they answer 401 (browser login prompt).
//  - /api/refresh: owner (any method) as before; WITHOUT login only POST is let through, marked ctx.data.owner=false, and
//    functions/api/refresh.js then applies the public rules (same-origin only, fixed dispatch, 15-minute global cooldown).
//    A public GET (status polling) is 401.
//  - /login: the "Owner login" button. 401 until the owner logs in, then 302 to "/" (the owner page).
//  - Fails closed: without DASHBOARD_PASSWORD only the public guest paths work; owner paths answer 500.
//  - /logout: always 401 with a static "logged out" page, before any credential check. It never calls ctx.next(),
//    reads no secret and serves no site content, so it cannot bypass auth or leak anything. The 401 for the same realm
//    makes the browser drop the cached Basic credentials (cancel the prompt, if one appears, to see the page).
const REALM = 'Basic realm="Stock desk", charset="UTF-8"';
const SEC = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer" };

async function digest(s) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
}
async function safeEqual(a, b) {
  const [x, y] = await Promise.all([digest(a), digest(b)]); // equal-length digests
  if (crypto.subtle.timingSafeEqual) return crypto.subtle.timingSafeEqual(x, y);
  let d = 0; for (let i = 0; i < x.length; i++) d |= x[i] ^ y[i]; return d === 0;
}
function deny(status, msg, extra = {}) {
  const h = { ...SEC, "Content-Type": "text/plain; charset=utf-8", ...extra };
  if (status === 401) h["WWW-Authenticate"] = REALM;
  return new Response(msg, { status, headers: h });
}
const LOGGED_OUT = `<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Logged out</title>
<style>body{font:16px -apple-system,system-ui,sans-serif;max-width:480px;margin:40px auto;padding:0 16px;color:#222}a{display:inline-block;margin-top:12px;padding:8px 14px;border:1px solid #ccc;border-radius:8px;text-decoration:none;color:#222;font-weight:600}</style></head>
<body><h1 style="font-size:20px">You are logged out of the stock desk</h1><p>Your saved login for this site was cleared. If your browser still logs you straight back in, close the tab or the browser and open it again.</p><a href="/login" id=li>Owner login</a> <a href="/guest/">Public view</a>
<script>document.getElementById('li').href='/login?t='+Date.now()</script></body></html>`;
function loggedOut() {
  return new Response(LOGGED_OUT, { status: 401, headers: { ...SEC, "Content-Type": "text/html; charset=utf-8", "WWW-Authenticate": REALM, "Clear-Site-Data": '"cache"' } });
}
function secure(res) {
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries(SEC)) out.headers.set(k, v);
  return out;
}

async function isOwner(ctx, full) {
  const auth = ctx.request.headers.get("Authorization") || "";
  if (!full || !auth.startsWith("Basic ")) return false;
  let given = "";
  // Basic credentials are base64 of UTF-8 bytes: decode the bytes as UTF-8 so non-ASCII passwords compare correctly.
  try { given = new TextDecoder().decode(Uint8Array.from(atob(auth.slice(6).trim()), (c) => c.charCodeAt(0))); }
  catch { return false; }
  return safeEqual(given, `laxmi:${full}`);
}

export async function onRequest(ctx) {
  const url = new URL(ctx.request.url);
  let path = url.pathname;
  if (path === "/logout" || path === "/logout/") return loggedOut();
  try { path = decodeURIComponent(path); } catch { return deny(404, "Not found."); }
  if (path.includes("..") || path.includes("\\")) return deny(404, "Not found.");
  const full = ctx.env.DASHBOARD_PASSWORD;
  const owner = await isOwner(ctx, full);
  if (path === "/guest" || path.startsWith("/guest/")) return secure(await ctx.next());          // public guest page
  if (path === "/" && !owner) return deny(302, "", { Location: "/guest/" });                       // public landing
  if (path === "/login" || path === "/login/") {                                                   // "Owner login" button
    if (!full) return deny(500, "Locked: server not configured.");
    return owner ? deny(302, "", { Location: "/" }) : deny(401, "Owner login required.");
  }
  if (path === "/api/refresh" && ctx.request.method === "POST") {                                 // public Refresh button
    ctx.data = ctx.data || {}; ctx.data.owner = owner;
    return secure(await ctx.next());
  }
  if (!full) return deny(500, "Locked: server not configured.");
  if (!owner) return deny(401, "Owner login required.");
  ctx.data = ctx.data || {}; ctx.data.owner = true;
  return secure(await ctx.next());
}

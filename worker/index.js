/**
 * Cloudflare Worker — secure proxy for RunPod Serverless.
 *
 * Browsers cannot set custom headers on WebSocket connections,
 * so this Worker injects the RunPod API key as an
 * Authorization: Bearer header on both HTTP and WS requests.
 *
 * Env vars (set via `wrangler secret put`):
 *   RUNPOD_ENDPOINT_ID  — e.g. "abc123"
 *   RUNPOD_API_KEY      — your RunPod API key
 */

const RUNPOD_BASE = (endpoint) => `${endpoint}.api.runpod.ai`;
const UPSTREAM_TIMEOUT_MS = 30000;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (!env.RUNPOD_ENDPOINT_ID || !env.RUNPOD_API_KEY) {
      return new Response(JSON.stringify({
        error: "Worker secrets not configured",
        detail: "RUNPOD_ENDPOINT_ID and/or RUNPOD_API_KEY missing",
      }), { status: 500, headers: { "content-type": "application/json" } });
    }

    const targetHost = RUNPOD_BASE(env.RUNPOD_ENDPOINT_ID);

    // WebSocket upgrade
    if (request.headers.get("Upgrade") === "websocket") {
      const targetUrl = `https://${targetHost}${url.pathname}${url.search}`;
      const headers = new Headers(request.headers);
      headers.set("Authorization", `Bearer ${env.RUNPOD_API_KEY}`);
      headers.set("Host", targetHost);

      let resp;
      try {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), UPSTREAM_TIMEOUT_MS);
        resp = await fetch(targetUrl, {
          method: request.method,
          headers,
          signal: controller.signal,
        });
        clearTimeout(timeout);
      } catch (err) {
        return new Response(JSON.stringify({
          error: "Upstream unreachable",
          detail: String(err),
          target: targetHost,
        }), { status: 502, headers: { "content-type": "application/json" } });
      }

      if (resp.status !== 101 || !resp.webSocket) {
        const body = await resp.text().catch(() => "");
        return new Response(JSON.stringify({
          error: "Upstream WebSocket handshake failed",
          status: resp.status,
          body: body.slice(0, 500),
        }), { status: 502, headers: { "content-type": "application/json" } });
      }

      const upstream = resp.webSocket;
      const [client, proxy] = new WebSocketPair();
      upstream.accept();
      proxy.accept();

      // Bidirectional pipe
      upstream.addEventListener("message", (e) => {
        try { proxy.send(e.data); } catch {}
      });
      proxy.addEventListener("message", (e) => {
        try { upstream.send(e.data); } catch {}
      });
      upstream.addEventListener("close", (e) => {
        try { proxy.close(e.code, e.reason); } catch {}
      });
      proxy.addEventListener("close", (e) => {
        try { upstream.close(e.code, e.reason); } catch {}
      });
      upstream.addEventListener("error", () => {
        try { proxy.close(); } catch {}
      });
      proxy.addEventListener("error", () => {
        try { upstream.close(); } catch {}
      });

      return new Response(null, { status: 101, webSocket: client });
    }

    // Regular HTTP proxy (for /api/corrections, /ping, etc.)
    const targetUrl = `https://${targetHost}${url.pathname}${url.search}`;
    const headers = new Headers(request.headers);
    headers.set("Authorization", `Bearer ${env.RUNPOD_API_KEY}`);
    headers.set("Host", targetHost);

    let resp;
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), UPSTREAM_TIMEOUT_MS);
      resp = await fetch(targetUrl, {
        method: request.method,
        headers,
        body: request.body,
        redirect: "manual",
        signal: controller.signal,
      });
      clearTimeout(timeout);
    } catch (err) {
      return new Response(JSON.stringify({
        error: "Upstream unreachable",
        detail: String(err),
        target: targetHost,
      }), { status: 502, headers: { "content-type": "application/json" } });
    }

    const respHeaders = new Headers(resp.headers);
    respHeaders.delete("transfer-encoding");
    return new Response(resp.body, {
      status: resp.status,
      statusText: resp.statusText,
      headers: respHeaders,
    });
  },
};

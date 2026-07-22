# Quran Hifz Aid — Cloudflare Worker Proxy

Browsers cannot set custom `Authorization` headers on `new WebSocket()`.
This Worker injects the RunPod API key so the frontend can connect securely.

## Setup

```bash
cd worker
npm i -g wrangler
wrangler login

# Set secrets (stored encrypted on Cloudflare, never in the repo)
wrangler secret put RUNPOD_ENDPOINT_ID   # e.g. abc123
wrangler secret put RUNPOD_API_KEY       # your RunPod API key

# Deploy
wrangler deploy
```

You'll get a URL like `https://quran-hifz-proxy.<your-subdomain>.workers.dev`.

## Frontend env vars

```
VITE_WS_URL=wss://quran-hifz-proxy.<your-subdomain>.workers.dev/ws
VITE_API_BASE=https://quran-hifz-proxy.<your-subdomain>.workers.dev
```

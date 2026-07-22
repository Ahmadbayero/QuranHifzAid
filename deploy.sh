#!/usr/bin/env bash
set -euo pipefail

# ──────────────────────────────────────────────────────────────
# Quran Hifz Aid — Serverless Deployment
#   Backend:    RunPod Serverless (Load Balancer, scale-to-zero GPU)
#   Proxy:      Cloudflare Worker (injects RunPod auth for browser WS)
#   App API:    FastAPI service (auth, billing, usage)
#   Frontend:   Netlify CDN (React, connects via Worker proxy)
#   Auth/DB:    Supabase (email/password + Google OAuth)
#   Billing:    DoDo Payments (subscriptions)
# ──────────────────────────────────────────────────────────────

IMAGE_NAME="quran-hifz-aid"
IMAGE_TAG="latest"

print_usage() {
    cat <<EOF
Usage: ./deploy.sh <command>

Serverless Backend (RunPod):
  build-serverless  Build serverless image (layered on base image)
  push-serverless   Push serverless image to Docker Hub
  build             Build the base GPU server Docker image (models + deps)
  push-registry     Push base image to Docker Hub (set DOCKER_USER env var)

CPU / Local (Docker):
  build-cpu     Build the CPU server Docker image (for local testing on macOS)
  run-cpu       Run CPU container locally on port 8000

App API (FastAPI):
  run-app-api   Run the app API locally on port 8001
  build-app-api Build the app API Docker image

Cloudflare Worker (Auth Proxy):
  deploy-worker Deploy the Cloudflare Worker proxy (requires wrangler)

Frontend (Netlify CDN):
  build-web     Build the React frontend (set VITE_WS_URL + VITE_API_BASE + VITE_SUPABASE_URL + VITE_APP_API_URL)
  deploy-web    Deploy frontend to Netlify (requires netlify CLI)

Instructions:
  runpod        Print RunPod Serverless deployment instructions
  netlify       Print Netlify frontend deployment instructions
  app-api       Print App API deployment instructions
EOF
}

# ──────────────────────────────────────────────────────────────
# GPU Server
# ──────────────────────────────────────────────────────────────

build() {
    echo "Building base GPU image $IMAGE_NAME:$IMAGE_TAG (linux/amd64) ..."
    echo "This includes CUDA, dependencies, and the fine-tuned model."
    echo "Only needed when dependencies or models change."
    docker build --platform linux/amd64 -t "$IMAGE_NAME:$IMAGE_TAG" .
    echo "Done. Image size:"
    docker images "$IMAGE_NAME:$IMAGE_TAG" --format "{{.Size}}"
}

build_serverless() {
    SERVERLESS_TAG="serverless-$(date +%Y%m%d%H%M%S)"
    echo "Building serverless image (layered on $IMAGE_NAME:$IMAGE_TAG) ..."
    docker build --platform linux/amd64 -f Dockerfile.serverless \
        -t "$IMAGE_NAME:serverless" \
        -t "$IMAGE_NAME:$SERVERLESS_TAG" .
    echo "Done. Tags: :serverless and :$SERVERLESS_TAG"
    docker images "$IMAGE_NAME:serverless" --format "{{.Size}}"
    echo "\n>>> Remember this tag for RunPod: $SERVERLESS_TAG <<<"
    echo ">>> Or update RunPod endpoint to: yourusername/quran-hifz-aid:$SERVERLESS_TAG <<<"
}

push_serverless() {
    if [ -z "${DOCKER_USER:-}" ]; then
        echo "Error: set DOCKER_USER env var first"
        echo "  export DOCKER_USER=yourusername"
        exit 1
    fi
    docker tag "$IMAGE_NAME:serverless" "$DOCKER_USER/$IMAGE_NAME:serverless"
    docker push "$DOCKER_USER/$IMAGE_NAME:serverless"
    # Also push timestamped tag if it exists
    LATEST_TS_TAG=$(docker images --format '{{.Tag}}' "$IMAGE_NAME" | grep '^serverless-[0-9]' | sort -r | head -1)
    if [ -n "$LATEST_TS_TAG" ]; then
        docker tag "$IMAGE_NAME:$LATEST_TS_TAG" "$DOCKER_USER/$IMAGE_NAME:$LATEST_TS_TAG"
        docker push "$DOCKER_USER/$IMAGE_NAME:$LATEST_TS_TAG"
        echo "Pushed: $DOCKER_USER/$IMAGE_NAME:serverless and :$LATEST_TS_TAG"
        echo "\n>>> Update RunPod endpoint image to: $DOCKER_USER/$IMAGE_NAME:$LATEST_TS_TAG <<<"
    else
        echo "Pushed to $DOCKER_USER/$IMAGE_NAME:serverless"
    fi
}

run_local() {
    echo "Starting GPU container (needs nvidia-container-toolkit)..."
    docker run --gpus all -p 8000:8000 "$IMAGE_NAME:$IMAGE_TAG"
}

build_cpu() {
    echo "Building CPU server image $IMAGE_NAME:cpu ..."
    docker build -f Dockerfile.cpu -t "$IMAGE_NAME:cpu" .
    echo "Done. Image size:"
    docker images "$IMAGE_NAME:cpu" --format "{{.Size}}"
}

run_cpu() {
    echo "Starting CPU container on port 8000 ..."
    if [ ! -f api/.env ]; then
        echo "Error: api/.env not found"
        echo "Create it first so the inference server gets the local auth settings."
        exit 1
    fi
    docker run --env-file api/.env \
        -e APP_API_URL="${APP_API_URL:-http://host.docker.internal:8001}" \
        -v "$(pwd)/corrections:/app/corrections" \
        -v "$(pwd)/000_versebyverse:/app/000_versebyverse" \
        -p 8000:8000 "$IMAGE_NAME:cpu"
}

push_registry() {
    if [ -z "${DOCKER_USER:-}" ]; then
        echo "Error: set DOCKER_USER env var first"
        echo "  export DOCKER_USER=yourusername"
        exit 1
    fi
    docker tag "$IMAGE_NAME:$IMAGE_TAG" "$DOCKER_USER/$IMAGE_NAME:$IMAGE_TAG"
    docker push "$DOCKER_USER/$IMAGE_NAME:$IMAGE_TAG"
    echo "Pushed to $DOCKER_USER/$IMAGE_NAME:$IMAGE_TAG"
}

deploy_worker() {
    echo "Deploying Cloudflare Worker proxy ..."
    cd worker
    if ! command -v wrangler &>/dev/null; then
        echo "Error: install wrangler first: npm i -g wrangler"
        exit 1
    fi
    wrangler deploy
    echo "Worker deployed! Set secrets with:"
    echo "  wrangler secret put RUNPOD_ENDPOINT_ID"
    echo "  wrangler secret put RUNPOD_API_KEY"
}

# ──────────────────────────────────────────────────────────────
# App API (FastAPI — auth, billing, usage)
# ──────────────────────────────────────────────────────────────

run_app_api() {
    echo "Starting app API on port 8001 ..."
    if [ ! -d api/.venv ]; then
        python3 -m venv api/.venv
    fi
    source api/.venv/bin/activate
    pip install -q -r api/requirements.txt
    uvicorn api.main:app --host 0.0.0.0 --port 8001 --reload
}

build_app_api() {
    echo "Building app API Docker image ..."
    docker build --platform linux/amd64 -f api/Dockerfile -t quran-hifz-app-api:latest .
    echo "Done."
}

# ──────────────────────────────────────────────────────────────
# Frontend (Netlify CDN)
# ──────────────────────────────────────────────────────────────

build_web() {
    echo "Building frontend..."
    if [ -z "${VITE_WS_URL:-}" ]; then
        echo "Error: set VITE_WS_URL to your Cloudflare Worker URL"
        echo "  export VITE_WS_URL='wss://quran-hifz-proxy.<sub>.workers.dev/ws'"
        echo "  export VITE_API_BASE='https://quran-hifz-proxy.<sub>.workers.dev'"
        exit 1
    fi
    if [ -z "${VITE_SUPABASE_URL:-}" ]; then
        echo "Error: set VITE_SUPABASE_URL to your Supabase project URL"
        echo "  export VITE_SUPABASE_URL='https://your-project.supabase.co'"
        exit 1
    fi
    if [ -z "${VITE_APP_API_URL:-}" ]; then
        echo "Error: set VITE_APP_API_URL to your app API URL"
        echo "  export VITE_APP_API_URL='https://your-app-api.example.com'"
        exit 1
    fi
    (cd web && npm run build)
    echo "Frontend built to web/dist/"
}

deploy_web() {
    build_web
    echo "Deploying to Netlify..."
    cd web
    if ! command -v netlify &>/dev/null; then
        echo "Error: install Netlify CLI first: npm i -g netlify-cli"
        exit 1
    fi
    netlify deploy --dir=dist --prod
    echo "Frontend deployed!"
}

# ──────────────────────────────────────────────────────────────
# Instructions
# ──────────────────────────────────────────────────────────────

runpod_instructions() {
    cat <<'EOF'
═══════════════════════════════════════════════════════════════
 RunPod Serverless Deployment (Load Balancer)
═══════════════════════════════════════════════════════════════

This uses RunPod Serverless with a Load Balancer endpoint.
GPU workers scale to zero when idle — you only pay when users
are actively reciting.

1. Build and push the base image (only when deps/models change):
   export DOCKER_USER=yourusername
   ./deploy.sh build
   ./deploy.sh push-registry

2. Build and push the serverless image (for code changes):
   ./deploy.sh build-serverless
   ./deploy.sh push-serverless

3. Go to https://www.runpod.io/console/serverless → New Endpoint

4. Choose "Import from Docker Registry" and enter:
   yourusername/quran-hifz-aid:serverless-<TIMESTAMP>
   (Use the timestamped tag printed by push-serverless — RunPod
    caches by tag, so a new tag forces a fresh pull.)

5. Configure the endpoint:
   - Endpoint Type: Load Balancer
   - GPU: NVIDIA T4 (cheapest, ~$0.25/hr)
   - Active Workers: 0  (scale to zero when idle)
   - Max Workers: 1-3    (depending on expected concurrent users)
   - Idle Timeout: 300   (5 min, keeps worker warm briefly)
   - Expose HTTP port 80

6. Set backend environment variables on the RunPod endpoint:
   INFERENCE_TOKEN_SECRET=<same value used by the app API>
   APP_API_URL=https://<app-api-url>
   APP_API_AUTH_TOKEN=<same internal token used by the app API>
   R2_ACCOUNT_ID=<your cloudflare account id>
   R2_ACCESS_KEY_ID=<r2 access key>
   R2_SECRET_ACCESS_KEY=<r2 secret key>
   R2_BUCKET=corrections-versebyverse

7. Note your Endpoint ID from the URL:
   https://<ENDPOINT_ID>.api.runpod.ai/ping

8. Deploy the Cloudflare Worker proxy:
   ./deploy.sh deploy-worker
   wrangler secret put RUNPOD_ENDPOINT_ID  # enter endpoint ID
   wrangler secret put RUNPOD_API_KEY      # enter RunPod API key

9. Verify backend auth wiring through the Worker health endpoint:
   curl https://<worker-url>/api/health
   # Expect auth.inference_token_secret_configured=true

10. Note the Worker URL, then deploy the frontend:
   export VITE_WS_URL='wss://<worker-url>/ws'
   export VITE_API_BASE='https://<worker-url>'
   export VITE_SUPABASE_URL='https://your-project.supabase.co'
   export VITE_SUPABASE_ANON_KEY='your-anon-key'
   export VITE_APP_API_URL='https://your-app-api.example.com'
   ./deploy.sh deploy-web

═══════════════════════════════════════════════════════════════
EOF
}

app_api_instructions() {
    cat <<'EOF'
═══════════════════════════════════════════════════════════════
 App API Deployment (FastAPI — auth, billing, usage)
═══════════════════════════════════════════════════════════════

The app API handles Supabase auth verification, DoDo Payments
billing, inference token minting, and usage tracking.

1. Set up Supabase:
   - Create a project at https://supabase.com
   - Run db/schema.sql in the SQL editor
   - Enable Email auth and Google OAuth provider
   - Note your project URL, anon key, service key, and JWT secret

2. Set up DoDo Payments:
   - Create products for monthly ($9.99) and yearly ($89.99)
   - Note the product IDs
   - Note your API key and webhook key
   - Set webhook URL to: https://<app-api-url>/webhooks/dodo

3. Configure environment:
   cp api/.env.example api/.env
   # Edit api/.env with your keys

4. Run locally:
   ./deploy.sh run-app-api

5. Or build and deploy as a container:
   ./deploy.sh build-app-api
   # Deploy to your hosting provider of choice

6. Set the following env vars on the inference backend:
   INFERENCE_TOKEN_SECRET=<same secret as app API>
   APP_API_URL=https://<app-api-url>
   APP_API_AUTH_TOKEN=<service token for usage reporting>

═══════════════════════════════════════════════════════════════
EOF
}


netlify_instructions() {
    cat <<'EOF'
═══════════════════════════════════════════════════════════════
 Netlify Frontend Deployment
═══════════════════════════════════════════════════════════════

1. Install Netlify CLI (if not already):
   npm i -g netlify-cli

2. Set env vars:
   export VITE_WS_URL='wss://quran-hifz-proxy.<sub>.workers.dev/ws'
   export VITE_API_BASE='https://quran-hifz-proxy.<sub>.workers.dev'
   export VITE_SUPABASE_URL='https://your-project.supabase.co'
   export VITE_SUPABASE_ANON_KEY='your-anon-key'
   export VITE_APP_API_URL='https://your-app-api.example.com'

3. Build and deploy:
   ./deploy.sh deploy-web

   Or manually:
   cd web && npm run build
   netlify deploy --dir=dist --prod

4. Your app will be live at:
   https://<your-site>.netlify.app/

   The frontend connects to the RunPod backend via the
   Cloudflare Worker proxy. GPU workers scale to zero
   when idle — you only pay when users are reciting.

═══════════════════════════════════════════════════════════════
EOF
}

case "${1:-}" in
    build)             build ;;
    build-serverless)  build_serverless ;;
    push-serverless)   push_serverless ;;
    run-local)         run_local ;;
    build-cpu)         build_cpu ;;
    run-cpu)           run_cpu ;;
    push-registry)     push_registry ;;
    deploy-worker)     deploy_worker ;;
    run-app-api)       run_app_api ;;
    build-app-api)     build_app_api ;;
    build-web)         build_web ;;
    deploy-web)        deploy_web ;;
    runpod)            runpod_instructions ;;
    netlify)           netlify_instructions ;;
    app-api)           app_api_instructions ;;
    *)                 print_usage; exit 1 ;;
esac

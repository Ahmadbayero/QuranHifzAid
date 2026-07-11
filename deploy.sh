#!/usr/bin/env bash
set -euo pipefail

# ──────────────────────────────────────────────────────────────
# Quran Hifz Aid — Split Deployment
#   GPU Server: RunPod / Lambda Labs (Docker, WebSocket + model)
#   Frontend:   Netlify CDN (React, connects to GPU server)
# ──────────────────────────────────────────────────────────────

IMAGE_NAME="quran-hifz-aid"
IMAGE_TAG="latest"

print_usage() {
    cat <<EOF
Usage: ./deploy.sh <command>

GPU Server (Docker):
  build         Build the GPU server Docker image
  run-local     Run GPU container locally (requires nvidia-docker)
  push-registry Push image to Docker Hub (set DOCKER_USER env var)
  ssh-deploy    Deploy GPU server via SSH (set REMOTE_HOST env var)

CPU / Local (Docker):
  build-cpu     Build the CPU server Docker image (for local testing on macOS)
  run-cpu       Run CPU container locally on port 8000

Frontend (Netlify CDN):
  build-web     Build the React frontend (set VITE_WS_URL + VITE_API_BASE)
  deploy-web    Deploy frontend to Netlify (requires netlify CLI)

Instructions:
  runpod        Print RunPod GPU deployment instructions
  lambda        Print Lambda Labs GPU deployment instructions
  netlify       Print Netlify frontend deployment instructions
EOF
}

# ──────────────────────────────────────────────────────────────
# GPU Server
# ──────────────────────────────────────────────────────────────

build() {
    echo "Building GPU server image $IMAGE_NAME:$IMAGE_TAG (linux/amd64) ..."
    docker build --platform linux/amd64 -t "$IMAGE_NAME:$IMAGE_TAG" .
    echo "Done. Image size:"
    docker images "$IMAGE_NAME:$IMAGE_TAG" --format "{{.Size}}"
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
    docker run -p 8000:8000 "$IMAGE_NAME:cpu"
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

ssh_deploy() {
    if [ -z "${REMOTE_HOST:-}" ]; then
        echo "Error: set REMOTE_HOST env var (e.g. ubuntu@1.2.3.4)"
        exit 1
    fi
    echo "Deploying GPU server to $REMOTE_HOST ..."

    rsync -avz --progress \
        --exclude='.venv' --exclude='__pycache__' --exclude='.git' \
        --exclude='000_images' --exclude='000_versebyverse' \
        --exclude='recitations' --exclude='Youtube' \
        --exclude='web' --exclude='*.pyc' \
        --exclude='.DS_Store' --exclude='*.ipynb' \
        ./ "$REMOTE_HOST":~/quran-hifz/

    ssh "$REMOTE_HOST" 'bash -s' <<'REMOTE'
set -euo pipefail
cd ~/quran-hifz

if ! command -v docker &>/dev/null; then
    curl -fsSL https://get.docker.com | sh
    sudo apt-get install -y nvidia-container-toolkit
    sudo systemctl restart docker
fi

docker build -t quran-hifz-aid .
docker stop quran-hifz 2>/dev/null || true
docker rm quran-hifz 2>/dev/null || true
docker run --gpus all -d -p 8000:8000 \
    --name quran-hifz \
    --restart unless-stopped \
    quran-hifz-aid

echo "GPU server starting on port 8000..."
echo "Check logs: docker logs -f quran-hifz"
REMOTE
}

# ──────────────────────────────────────────────────────────────
# Frontend (Netlify CDN)
# ──────────────────────────────────────────────────────────────

build_web() {
    echo "Building frontend..."
    if [ -z "${VITE_WS_URL:-}" ]; then
        echo "Error: set VITE_WS_URL to your GPU server's WebSocket URL"
        echo "  export VITE_WS_URL='wss://<pod-id>-8000.proxy.runpod.net/ws'"
        echo "  export VITE_API_BASE='https://<pod-id>-8000.proxy.runpod.net'"
        exit 1
    fi
    cd web && npm run build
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
 RunPod GPU Server Deployment
═══════════════════════════════════════════════════════════════

1. Build and push the GPU server image:
   export DOCKER_USER=yourusername
   ./deploy.sh build
   ./deploy.sh push-registry

2. Go to https://www.runpod.io → Pods → Deploy

3. Select a GPU pod:
   - GPU: NVIDIA T4 (cheapest, ~$0.25/hr) or RTX 4090 (~$0.40/hr)
   - Template: "PyTorch" or any CUDA 12.x template
   - Disk: 5 GB container disk is enough

4. Set the pod's Docker image to:
   yourusername/quran-hifz-aid:latest

5. Expose port 8000 (HTTP):
   - Add a TCP port mapping: 8000 → 8000

6. Start the pod. The server auto-starts on boot.
   Note your pod URL, e.g.:
   https://<pod-id>-8000.proxy.runpod.net/

7. Deploy the frontend (see ./deploy.sh netlify) with:
   VITE_WS_URL=wss://<pod-id>-8000.proxy.runpod.net/ws
   VITE_API_BASE=https://<pod-id>-8000.proxy.runpod.net

═══════════════════════════════════════════════════════════════
EOF
}

lambda_instructions() {
    cat <<'EOF'
═══════════════════════════════════════════════════════════════
 Lambda Labs GPU Server Deployment
═══════════════════════════════════════════════════════════════

1. Launch a GPU instance:
   - Go to https://lambdalabs.com → Instances → Launch
   - GPU: NVIDIA T4 ($0.25/hr) or RTX 6000 Ada
   - Image: Ubuntu 22.04 + CUDA 12.x

2. SSH into the instance, then:

   # Install Docker
   curl -fsSL https://get.docker.com | sh
   sudo apt-get install -y nvidia-container-toolkit
   sudo systemctl restart docker

   # Pull and run
   docker pull yourusername/quran-hifz-aid:latest
   docker run --gpus all -d -p 8000:8000 \
     --name quran-hifz \
     --restart unless-stopped \
     yourusername/quran-hifz-aid:latest

3. Open port 8000 in Lambda's firewall settings.

4. Note your server URL: http://<instance-ip>:8000/

5. Deploy the frontend (see ./deploy.sh netlify) with:
   VITE_WS_URL=ws://<instance-ip>:8000/ws
   VITE_API_BASE=http://<instance-ip>:8000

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

2. Set env vars pointing to your GPU server:
   export VITE_WS_URL='wss://<pod-id>-8000.proxy.runpod.net/ws'
   export VITE_API_BASE='https://<pod-id>-8000.proxy.runpod.net'

3. Build and deploy:
   ./deploy.sh deploy-web

   Or manually:
   cd web && npm run build
   netlify deploy --dir=dist --prod

4. Your app will be live at:
   https://<your-site>.netlify.app/

   The frontend connects to the GPU server via WebSocket.
   The GPU server only needs to be running when you're using the app.

═══════════════════════════════════════════════════════════════
EOF
}

case "${1:-}" in
    build)         build ;;
    run-local)     run_local ;;
    build-cpu)     build_cpu ;;
    run-cpu)       run_cpu ;;
    push-registry) push_registry ;;
    ssh-deploy)    ssh_deploy ;;
    build-web)     build_web ;;
    deploy-web)    deploy_web ;;
    runpod)        runpod_instructions ;;
    lambda)        lambda_instructions ;;
    netlify)       netlify_instructions ;;
    *)             print_usage; exit 1 ;;
esac

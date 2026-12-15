# Production-grade frontend Dockerfile
# Multi-stage build: Node.js builder + nginx production
#
# Stage 1: Builder (Node.js) - Installs deps, builds production assets
# Stage 2: Production (nginx alpine) - Serves static files + reverse proxies API

# ── Builder Stage ──────────────────────────────────────────────────────────
FROM node:26-alpine@sha256:86e5f875d14818ce8131f24a3e8936c20694140045b8f03b645e60534852424e AS builder

WORKDIR /app

# Copy package files first (better layer caching)
COPY package.json package-lock.json ./
RUN npm ci

# Copy source code and build
COPY . ./
RUN npm run build

# ── Production Stage ────────────────────────────────────────────────────────
# INF-26: digest-pinned, unprivileged nginx (runs as uid 101 `nginx`, listens
# on 8080 — see nginx.conf and the compose port map 5173:8080).
FROM nginxinc/nginx-unprivileged:alpine@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e

# Copy nginx configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Copy built assets from builder stage
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 8080

USER nginx

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/health || exit 1

# Start nginx in foreground (Docker best practice)
CMD ["nginx", "-g", "daemon off;"]

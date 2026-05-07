# CoherentConnect Frontend — Next.js 16 standalone
# Build context: frontend/
# Build from frontend/:
#   docker build -t cc-frontend .

# ── Stage 1: deps ────────────────────────────────────────────────────────────
FROM node:20-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund

# ── Stage 2: builder ─────────────────────────────────────────────────────────
FROM node:20-alpine AS builder
WORKDIR /app

COPY --from=deps /app/node_modules ./node_modules
COPY . .

# Next build reads NEXT_PUBLIC_* and Auth0 vars at build time (static page-data
# collection instantiates Auth0Client). Values are passed via docker-compose build
# args from .env.
#
# NOTE: AUTH0_CLIENT_SECRET and AUTH0_SECRET are baked into image layers via ARG
# and are retrievable via `docker history`. Acceptable here because the image stays
# on a single private host and is never pushed to a public registry. If that ever
# changes, switch to BuildKit `--secret` mounts or defer Auth0Client init to
# runtime via dynamic imports.
ARG NEXT_PUBLIC_HERO_VARIANT=india
ARG AUTH0_DOMAIN
ARG AUTH0_CLIENT_ID
ARG AUTH0_CLIENT_SECRET
ARG AUTH0_SECRET
ARG AUTH0_ISSUER_BASE_URL
ARG APP_BASE_URL
ARG NEXT_PUBLIC_RAZORPAY_KEY_ID
ENV NEXT_PUBLIC_HERO_VARIANT=${NEXT_PUBLIC_HERO_VARIANT} \
    AUTH0_DOMAIN=${AUTH0_DOMAIN} \
    AUTH0_CLIENT_ID=${AUTH0_CLIENT_ID} \
    AUTH0_CLIENT_SECRET=${AUTH0_CLIENT_SECRET} \
    AUTH0_SECRET=${AUTH0_SECRET} \
    AUTH0_ISSUER_BASE_URL=${AUTH0_ISSUER_BASE_URL} \
    APP_BASE_URL=${APP_BASE_URL} \
    NEXT_PUBLIC_RAZORPAY_KEY_ID=${NEXT_PUBLIC_RAZORPAY_KEY_ID} \
    NEXT_TELEMETRY_DISABLED=1 \
    NODE_ENV=production

RUN npm run build

# ── Stage 3: runner ──────────────────────────────────────────────────────────
FROM node:20-alpine AS runner
WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

RUN addgroup -g 1001 -S nodejs && adduser -S -u 1001 -G nodejs nextjs

# Next.js standalone output ships a minimal node_modules + server.js
COPY --from=builder --chown=nextjs:nodejs /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD wget -qO- --tries=1 --timeout=3 http://localhost:3000/ >/dev/null 2>&1 || exit 1

CMD ["node", "server.js"]

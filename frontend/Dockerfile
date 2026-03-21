# ── Stage 1: Install dependencies ──────────────────────────────────────
FROM node:20-alpine AS deps

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm ci

# ── Stage 2: Dev (Vite dev server) ────────────────────────────────────
FROM node:20-alpine AS dev

WORKDIR /app

COPY --from=deps /app/node_modules ./node_modules
COPY package.json vite.config.ts tsconfig.json ./
COPY entrypoint.sh ./
RUN chmod +x entrypoint.sh

EXPOSE 3000
CMD ["./entrypoint.sh"]

# ── Stage 3: Build static assets ──────────────────────────────────────
FROM deps AS builder

COPY . .
RUN npm run build

# ── Stage 4: Production (Nginx) ───────────────────────────────────────
FROM nginx:alpine AS production

RUN apk add --no-cache apache2-utils

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

# Default htpasswd (admin:coonet) — override by mounting your own file
RUN htpasswd -cb /etc/nginx/.htpasswd admin coonet

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD wget -qO- http://localhost/api/health || exit 1

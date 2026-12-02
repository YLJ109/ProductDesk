FROM node:24-alpine AS build
WORKDIR /app
RUN npm install --global pnpm@10.11.0
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build
FROM caddy:2.10.2-alpine
COPY --from=build /app/dist /srv
COPY deploy/app/Caddyfile /etc/caddy/Caddyfile

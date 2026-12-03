FROM node:24-alpine AS build
WORKDIR /app
RUN npm install --global pnpm@10.11.0
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build
FROM nginx:1.30.8-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY deploy/app/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY deploy/app/nginx/locations.conf /etc/nginx/productdesk/locations.conf

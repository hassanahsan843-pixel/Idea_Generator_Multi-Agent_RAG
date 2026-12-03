# M1 Web UI - multi-stage: build with Node, serve with unprivileged nginx. Context: services/ui
FROM node:22.12-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY tsconfig.json vite.config.ts index.html ./
COPY public ./public
COPY src ./src
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
USER root
# Security: pull fixed OS packages (Trivy CRITICAL gate); the base image tag stays pinned
RUN apk upgrade --no-cache
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY nginx/40-config.sh /docker-entrypoint.d/40-config.sh
COPY --from=build /app/dist /usr/share/nginx/html
RUN chmod 0755 /docker-entrypoint.d/40-config.sh && chown -R 101:101 /usr/share/nginx/html
USER 101
EXPOSE 8080

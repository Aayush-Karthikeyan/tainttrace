# The website image. Build it from the repository root:
#   docker build -t tainttrace-web:local frontend

FROM node:24.24.0-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6 AS node

FROM node AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 TAINTTRACE_IMAGE_BUILD=1
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --strict-peer-deps --no-audit --no-fund --no-update-notifier
COPY . .
RUN node scripts/next.mjs build && rm -rf .next/cache

# The final image has Node.js and the standalone output. It has no npm, source or build tools.
FROM node AS web
RUN rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
        /usr/local/bin/yarn /usr/local/bin/yarnpkg /usr/local/bin/pnpm /usr/local/bin/pnpx /opt/yarn-* \
    && groupadd --gid 10001 tainttrace \
    && useradd --uid 10001 --gid 10001 --home-dir /tmp --no-create-home --shell /usr/sbin/nologin tainttrace
WORKDIR /app
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
# Loopback only by default. compose.yaml opens it to the container network and publishes one port.
# As a container it calls http://api:8000 and shows the demonstration notice.
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=127.0.0.1 PORT=3000 HOME=/tmp \
    TAINTTRACE_RUNTIME=container
USER 10001:10001
CMD ["node", "server.js"]

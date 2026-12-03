FROM node:24.23.0-trixie-slim@sha256:83079001d4ca6bf276035aa1c7b819b9542fc87a858a4fdc52ccc014bbf92143
# upgrade: take Debian security point releases newer than the pinned base digest;
# declared components are then drift-checked against security/supply-chain/components.json.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && apt-get install -y --no-install-recommends python3 openssl ca-certificates tpm2-tools && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/vl
COPY spikes/tuf-offline/package.json spikes/tuf-offline/package-lock.json ./
# npm/corepack are build tools only: removing them drops their bundled dependencies from the runtime image.
RUN npm ci --ignore-scripts --no-audit --no-fund && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack
COPY spikes/tuf-offline/ /opt/vl/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
ENTRYPOINT ["python3","/opt/vl/authority_service.py","--state","/data/state","--keys","/data/keys","--config","/data/acl.json","--tuf-module","/opt/vl/node_modules/tuf-js","--port","8794","--bind","0.0.0.0"]

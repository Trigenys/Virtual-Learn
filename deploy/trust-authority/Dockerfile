FROM node:24.15.0-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 openssl ca-certificates tpm2-tools && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/vl
COPY spikes/tuf-offline/package.json spikes/tuf-offline/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY spikes/tuf-offline/ /opt/vl/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
ENTRYPOINT ["python3","/opt/vl/authority_service.py","--state","/data/state","--keys","/data/keys","--config","/data/acl.json","--tuf-module","/opt/vl/node_modules/tuf-js","--port","8794","--bind","0.0.0.0"]

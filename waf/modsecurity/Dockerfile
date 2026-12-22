FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends nginx libnginx-mod-http-modsecurity && rm -rf /var/lib/apt/lists/*
COPY nginx.conf /etc/nginx/nginx.conf
COPY rules.conf /etc/nginx/modsecurity-rules.conf
RUN touch /var/log/nginx/modsec-audit.log && chown www-data:www-data /var/log/nginx/modsec-audit.log
CMD ["nginx","-g","daemon off;"]

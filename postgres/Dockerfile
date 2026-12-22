FROM postgres:16-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip python3-psycopg2 && pip3 install --break-system-packages --no-cache-dir 'patroni[etcd3]==4.0.5' && rm -rf /var/lib/apt/lists/*
COPY entrypoint.sh /patroni-entrypoint.sh
RUN chmod +x /patroni-entrypoint.sh
ENTRYPOINT ["/patroni-entrypoint.sh"]

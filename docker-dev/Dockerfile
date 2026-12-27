# Toolchain only. Code, packages and data live in the mounts defined in compose.yml.
FROM node:20-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-dev python3-venv build-essential pkg-config git \
    mariadb-client libmariadb-dev libffi-dev libssl-dev libjpeg-dev zlib1g-dev \
    libmagic1 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 wkhtmltopdf \
    && rm -rf /var/lib/apt/lists/*
ENV PATH=/home/frappe/bench/env/bin:$PATH
WORKDIR /home/frappe/bench

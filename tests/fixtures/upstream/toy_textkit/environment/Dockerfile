FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir "pytest==8.4.2"
WORKDIR /app
COPY repo/ /app/
RUN git init -q && git config user.email dev@example.com && git config user.name dev \
    && git add -A && git commit -qm base

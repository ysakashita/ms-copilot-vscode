# ベースイメージのタグは pyproject.toml の playwright のバージョンと
# 一致させること(ズレるとブラウザ本体が合わなくなる)。
# Xvfbはこのベースイメージに同梱されている(非ヘッドレス表示用)。
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

RUN apt-get update && apt-get install -y --no-install-recommends \
      supervisor \
      curl \
      python3-venv \
      socat \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY src/ src/
COPY config/ config/
# ベースイメージのPythonにはDebianのapt管理パッケージ(typing_extensions等)
# が入っており、素の pip install はそれと衝突するため venv を作る。
RUN python3 -m venv /app/.venv \
    && /app/.venv/bin/pip install --no-cache-dir .

COPY docker/supervisord.conf /etc/supervisor/supervisord.conf
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh \
    && mkdir -p /data/profile /data/debug \
    && chown -R pwuser:pwuser /app /data

ENV DISPLAY=:99 \
    PROFILE_DIR=/data/profile \
    CDP_PORT=9222

# 11434: Ollama互換API / 9222: Chrome DevTools Protocol(初回ログイン・
# CAPTCHA対応用。127.0.0.1のみに公開し、chrome://inspect から操作する)
EXPOSE 11434 9222

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -f http://localhost:11434/healthz || exit 1

USER pwuser

ENTRYPOINT ["/entrypoint.sh"]

# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL org.opencontainers.image.title="ai-issue-resolver-sandbox" \
      org.opencontainers.image.description="Ambiente isolado para execucao e validacao de patches do ai-issue-resolver"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GIT_TERMINAL_PROMPT=0 \
    PYTHONPATH=/workspace:/workspace/src \
    COLUMNS=10000 \
    PY_COLORS=0 \
    NO_COLOR=1 \
    PYTEST_ADDOPTS="" \
    HOME=/tmp

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        git \
        ripgrep \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
        pytest>=8.0 \
        ruff>=0.6 \
        mypy>=1.11 \
        urllib3>=2.0 \
        charset-normalizer>=3.0 \
        idna>=3.0 \
        certifi \
        pytest-mock \
        pytest-httpbin \
        trustme \
        PySocks

RUN python -c "import pathlib, site; p = pathlib.Path(site.getsitepackages()[0]) / 'sitecustomize.py'; p.write_text('import os, sys\nsrc = \"/workspace/src\"\nif os.path.isdir(src) and src not in sys.path:\n    sys.path.insert(0, src)\n', encoding='utf-8')"

# Permite operacoes Git em /workspace mesmo quando o container executa com --user <host_uid>:<host_gid>
RUN git config --system --add safe.directory /workspace && \
    git config --system user.name "Sandbox Agent" && \
    git config --system user.email "sandbox@ai-issue-resolver.local"

RUN groupadd --gid 1000 sandbox && \
    useradd --uid 1000 --gid 1000 --create-home --home-dir /home/sandbox --shell /bin/sh sandbox && \
    mkdir -p /workspace && \
    chmod 0777 /workspace

COPY entrypoint.sh /usr/local/bin/sandbox-entrypoint.sh
RUN chmod 0755 /usr/local/bin/sandbox-entrypoint.sh

WORKDIR /workspace
USER sandbox

ENTRYPOINT ["/usr/local/bin/sandbox-entrypoint.sh"]
CMD ["sleep", "infinity"]

# syntax=docker/dockerfile:1
# Imagem da interface (Streamlit) para deploy. Ela não roda código das bibliotecas: cria os contêineres
# do sandbox (docker/Dockerfile) pelo socket do Docker do host ("Docker-out-of-Docker").
FROM docker:29-cli AS docker-cli

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# Mesmo uid do sandbox (1000): o backend repassa o uid do processo para os contêineres que cria,
# então rodar como root aqui faria o sandbox rodar como root também.
RUN useradd --uid 1000 --create-home app && mkdir -p .cache results private_eval && chown -R app .cache results private_eval
USER app
EXPOSE 8501
CMD ["streamlit", "run", "app/main.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]

# Sandbox Docker (`ai-issue-resolver`)

Este diretório contém a definição da imagem de container utilizada pelo backend `docker` do `EnvironmentManager` (`src/environments/backends.py`).

## Conteúdo

- `Dockerfile`: Imagem baseada em `python:3.12-slim` com `git`, `ripgrep`, `pytest`, `ruff` e `mypy` pré-instalados, configuração global `safe.directory=/workspace` e execução sem privilégios de `root`.
- `entrypoint.sh`: Inicializa `HOME` gravável para mapeamentos dinâmicos `--user <uid>:<gid>` e trata `SIGTERM`/`SIGINT` para teardown rápido.
- `docker-compose.yml`: Especificação de build e parâmetros padrão de hardening (`network_mode: none`, `cap_drop: ALL`, `no-new-privileges`).
- `.dockerignore`: Impede envio de caches e arquivos sensíveis ao contexto de build.

## Build manual da imagem

```bash
docker build -t ai-issue-resolver-sandbox:latest -f docker/Dockerfile docker/
```

Ou via Docker Compose:

```bash
docker compose -f docker/docker-compose.yml build
```

## Uso no `EnvironmentManager`

```python
from src.environments import DockerConfig, EnvironmentManager

with EnvironmentManager(
    backend="docker",
    docker_config=DockerConfig(
        image="ai-issue-resolver-sandbox:latest",
        auto_build=True,  # Constrói a partir de docker/Dockerfile se ainda não existir localmente
    ),
) as env:
    env.setup("/caminho/para/repositorio")
    result = env.execute(["pytest", "-q"])
```

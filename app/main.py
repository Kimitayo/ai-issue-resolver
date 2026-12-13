
"""
Interface principal do AI Issue Resolver

Responsabilidades
- Exibir a issue congelada pelo seletor
- Apresentar as métricas da seleção
- Configurar o orçamento do experimento
- Executar as três arquiteturas usando o Docker
- Exibir os relatórios produzidos pelo benchmark
"""

import os
import shutil
import subprocess
import sys

from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# Define a raiz do projeto para permitir os imports internos
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from src.environments.models import DEFAULT_SANDBOX_IMAGE
from src.selection.metrics import SelectionMetrics
from src.selection.snapshot import load_selection_snapshot


# Configura os diretórios utilizados pela aplicação
FIXTURES_DIR = PROJECT_ROOT / "fixtures" / "selections"
SELECTIONS_DIR = PROJECT_ROOT / "results" / "selections"
RESULTS_DIR = PROJECT_ROOT / "results"


def discover_snapshots() -> tuple[list[dict], list[str]]:
    """Localiza snapshots válidos e suas métricas correspondentes"""

    snapshots = []
    errors = []

    directories = [
        FIXTURES_DIR,
        SELECTIONS_DIR,
    ]

    discovered_paths = set()

    # Procura snapshots nos diretórios conhecidos
    for directory in directories:

        if not directory.exists():
            continue

        for path in directory.glob("*.json"):

            # Ignora arquivos que armazenam somente métricas
            if path.name.endswith("-metrics.json"):
                continue

            if path.resolve() in discovered_paths:
                continue

            discovered_paths.add(path.resolve())

            # Localiza o arquivo de métricas correspondente
            metrics_path = path.with_name(
                f"{path.stem}-metrics.json"
            )

            if not metrics_path.exists():
                errors.append(
                    f"Métricas ausentes para {path.name}"
                )
                continue

            try:
                # Valida o snapshot usando o schema do projeto
                snapshot = load_selection_snapshot(path)

                # Valida as métricas da seleção
                metrics = SelectionMetrics.model_validate_json(
                    metrics_path.read_text(encoding="utf-8")
                )

                case = snapshot.selection.case

                if case is None:
                    continue

                # Cria uma identificação para a interface
                label = (
                    f"{case.repository} | "
                    f"#{case.issue_number} | "
                    f"Seed {case.seed} | "
                    f"{path.name}"
                )

                snapshots.append({
                    "label": label,
                    "snapshot_path": path.resolve(),
                    "metrics_path": metrics_path.resolve(),
                    "snapshot": snapshot,
                    "metrics": metrics,
                    "case": case,
                })

            except Exception as exc:
                errors.append(
                    f"Não foi possível carregar {path.name}: {exc}"
                )

    # Exibe primeiro os snapshots mais recentes
    snapshots.sort(
        key=lambda item: item["snapshot_path"].stat().st_mtime,
        reverse=True,
    )

    return snapshots, errors


def format_number(value, decimals: int = 0) -> str:
    """Formata números sem transformar valores ausentes em zero"""

    if value is None:
        return "Não informado"

    if decimals:
        return f"{value:,.{decimals}f}"

    return f"{value:,}"


def format_currency(value) -> str:
    """Formata valores monetários em dólares"""

    if value is None:
        return "Indisponível"

    return f"US$ {value:.6f}"


def check_docker() -> tuple[bool, str]:
    """Verifica o Docker Engine e a imagem do sandbox"""

    # Confirma que o Docker está instalado
    if shutil.which("docker") is None:
        return False, "Docker não encontrado no PATH"

    try:
        # Verifica a comunicação com o Docker Engine
        engine = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if engine.returncode != 0:
            return False, "Docker Engine não está disponível"

        # Verifica se a imagem do projeto foi construída
        image = subprocess.run(
            ["docker", "image", "inspect", DEFAULT_SANDBOX_IMAGE],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if image.returncode != 0:
            return False, (
                f"Imagem {DEFAULT_SANDBOX_IMAGE} não encontrada. "
                "Construa a imagem antes de executar o benchmark"
            )

        return True, "Docker Engine e imagem disponíveis"

    except subprocess.TimeoutExpired:
        return False, "Tempo esgotado ao verificar o Docker"

    except OSError as exc:
        return False, f"Falha ao consultar Docker: {exc}"


def execute_benchmark(
    selected: dict,
    max_attempts: int,
    max_tool_calls: int,
    max_seconds: int,
    max_tokens: int,
    max_generation_attempts: int,
) -> None:
    """Executa o benchmark completo utilizando o orquestrador existente"""

    # Gera um diretório exclusivo para esta execução
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    output_dir = (
        RESULTS_DIR
        / "streamlit"
        / f"run_{timestamp}"
    )

    # Monta o comando usando o módulo oficial do experimento
    command = [
        sys.executable,
        "-u",
        "-m",
        "src.experiment",
        "--out",
        str(output_dir),
        "--snapshot",
        str(selected["snapshot_path"]),
        "--selection-metrics",
        str(selected["metrics_path"]),
        "--backend",
        "docker",
        "--max-attempts",
        str(max_attempts),
        "--max-tool-calls",
        str(max_tool_calls),
        "--max-seconds",
        str(max_seconds),
        "--max-tokens",
        str(max_tokens),
        "--max-generation-attempts",
        str(max_generation_attempts),
    ]

    # Prepara o ambiente do processo filho
    environment = os.environ.copy()
    environment["PYTHONUNBUFFERED"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"

    logs = []

    st.subheader("Execução do benchmark")

    log_placeholder = st.empty()

    try:
        # Inicia o experimento em um processo independente
        with st.status(
            "Executando as três arquiteturas...",
            expanded=True,
        ) as execution_status:

            process = subprocess.Popen(
                command,
                cwd=PROJECT_ROOT,
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )

            # Atualiza os logs enquanto o experimento executa
            if process.stdout is not None:

                for line in process.stdout:

                    logs.append(line.rstrip())

                    # Mantém os últimos registros visíveis
                    log_placeholder.code(
                        "\n".join(logs[-150:]),
                        language="text",
                    )

            return_code = process.wait()

            if return_code == 0:

                execution_status.update(
                    label="Benchmark concluído com sucesso",
                    state="complete",
                    expanded=False,
                )

                # Registra a localização da execução
                st.session_state["last_run_dir"] = str(output_dir)

                st.success("As três arquiteturas foram executadas")

                report_path = output_dir / "report.md"

                if report_path.exists():

                    st.subheader("Relatório produzido")

                    st.markdown(
                        report_path.read_text(encoding="utf-8")
                    )

            else:

                execution_status.update(
                    label="Falha na execução do benchmark",
                    state="error",
                    expanded=True,
                )

                st.error(
                    f"O processo terminou com código {return_code}"
                )

                st.code(
                    "\n".join(logs[-100:]),
                    language="text",
                )

    except Exception as exc:

        st.error(
            f"Não foi possível iniciar o experimento: {exc}"
        )


def discover_reports() -> list[Path]:
    """Localiza relatórios públicos de experimentos anteriores"""

    if not RESULTS_DIR.exists():
        return []

    reports = list(RESULTS_DIR.rglob("report.md"))

    # Ordena os relatórios pela data de modificação
    reports.sort(
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    return reports


def render_overview(selected: dict) -> None:
    """Apresenta as informações da issue congelada"""

    case = selected["case"]
    metrics = selected["metrics"]

    st.header("Visão geral")

    st.write(
        "Issue selecionada e congelada para o experimento"
    )

    # Identificação do caso
    st.subheader(case.title)

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Repositório",
        case.repository,
    )

    col2.metric(
        "Issue",
        f"#{case.issue_number}",
    )

    col3.metric(
        "Seed",
        str(case.seed),
    )

    # Informações técnicas do caso
    with st.expander("Detalhes da issue", expanded=True):

        st.markdown(case.description or "Sem descrição disponível")

        st.markdown("**Commit congelado**")

        st.code(case.base_commit, language="text")

        st.write(f"Versão Python: {case.python_version}")

        st.write(
            f"Motivo da seleção: {case.selection_reason}"
        )

    # Métricas da seleção
    st.divider()

    st.subheader("Métricas da seleção")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Chamadas ao modelo",
        format_number(metrics.model_calls),
    )

    col2.metric(
        "Tokens de entrada",
        format_number(metrics.input_tokens),
    )

    col3.metric(
        "Tokens de saída",
        format_number(metrics.output_tokens),
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Latência",
        f"{format_number(metrics.latency_seconds, 2)} s",
    )

    col2.metric(
        "Custo da seleção",
        format_currency(metrics.cost_usd),
    )

    col3.metric(
        "Modelo",
        metrics.model,
    )

    st.caption(
        f"Snapshot: {selected['snapshot_path']}"
    )


def render_execution(selected: dict) -> None:
    """Apresenta os controles para executar o benchmark"""

    st.header("Executar benchmark")

    st.write(
        "O sistema executará Workflow, Single Agent e Multi-Agent "
        "sobre a mesma issue congelada"
    )

    metrics = selected["metrics"]

    configured_model = os.getenv("LLM_MODEL", "").strip()
    api_key_available = bool(
        os.getenv("GOOGLE_API_KEY", "").strip()
    )

    # Verifica se o modelo corresponde ao utilizado na seleção
    model_matches = (
        configured_model == metrics.model
        and bool(configured_model)
    )

    st.info(
        f"Modelo configurado: {configured_model or 'Não configurado'}"
    )

    if not api_key_available:
        st.error("GOOGLE_API_KEY não foi configurada no arquivo .env")

    if not model_matches:
        st.warning(
            f"O modelo configurado precisa ser {metrics.model}, "
            "o mesmo utilizado na seleção congelada"
        )

    st.warning(
        "A execução realiza chamadas reais ao Gemini e pode gerar "
        "custos de API. As três arquiteturas serão executadas "
        "sequencialmente"
    )

    st.divider()

    st.subheader("Orçamento computacional")

    col1, col2 = st.columns(2)

    with col1:

        max_attempts = st.number_input(
            "Tentativas de implementação",
            min_value=1,
            max_value=10,
            value=3,
            step=1,
        )

        max_tool_calls = st.number_input(
            "Chamadas de ferramentas",
            min_value=1,
            max_value=100,
            value=30,
            step=1,
        )

        max_generation_attempts = st.number_input(
            "Tentativas de geração de rubricas",
            min_value=1,
            max_value=20,
            value=6,
            step=1,
        )

    with col2:

        max_seconds = st.number_input(
            "Tempo máximo por arquitetura (segundos)",
            min_value=60,
            max_value=3600,
            value=600,
            step=60,
        )

        max_tokens = st.number_input(
            "Tokens máximos por arquitetura",
            min_value=10000,
            max_value=1000000,
            value=200000,
            step=10000,
        )

    st.divider()

    # Exige confirmação antes de iniciar chamadas pagas
    confirmed = st.checkbox(
        "Estou ciente de que o benchmark pode gerar custos de API",
    )

    can_execute = (
        confirmed
        and api_key_available
        and model_matches
    )

    if st.button(
        "Executar benchmark completo",
        type="primary",
        disabled=not can_execute,
        use_container_width=True,
    ):

        # Confirma a disponibilidade do Docker antes da execução
        docker_available, docker_message = check_docker()

        if not docker_available:

            st.error(docker_message)

        else:

            st.success(docker_message)

            execute_benchmark(
                selected=selected,
                max_attempts=int(max_attempts),
                max_tool_calls=int(max_tool_calls),
                max_seconds=int(max_seconds),
                max_tokens=int(max_tokens),
                max_generation_attempts=int(max_generation_attempts),
            )


def render_results() -> None:
    """Apresenta os relatórios gerados pelos experimentos"""

    st.header("Resultados dos experimentos")

    reports = discover_reports()

    if not reports:

        st.info(
            "Nenhum relatório foi encontrado. "
            "Execute um benchmark para gerar os primeiros resultados"
        )

        return

    # Cria opções com os caminhos relativos dos relatórios
    report_options = {
        str(path.relative_to(PROJECT_ROOT)): path
        for path in reports
    }

    selected_report = st.selectbox(
        "Selecione um relatório",
        options=list(report_options.keys()),
    )

    report_path = report_options[selected_report]

    # Exibe a data da última modificação
    modified_at = datetime.fromtimestamp(
        report_path.stat().st_mtime
    )

    st.caption(
        f"Última atualização: {modified_at:%d/%m/%Y %H:%M:%S}"
    )

    st.divider()

    # Apresenta o conteúdo do relatório
    content = report_path.read_text(encoding="utf-8")

    st.markdown(content)


def main() -> None:
    """Inicializa e controla a aplicação Streamlit"""

    # Carrega as variáveis do arquivo .env
    load_dotenv(PROJECT_ROOT / ".env")

    # Configura a página
    st.set_page_config(
        page_title="AI Issue Resolver",
        page_icon="🧩",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    st.title("AI Issue Resolver")

    st.caption(
        "Sistema experimental de resolução automática de issues "
        "com comparação entre arquiteturas agênticas"
    )

    # Descobre os casos disponíveis
    snapshots, errors = discover_snapshots()

    if not snapshots:

        st.error(
            "Nenhum snapshot válido com métricas foi encontrado"
        )

        if errors:
            with st.expander("Detalhes dos problemas"):
                st.write(errors)

        return

    # Menu lateral
    with st.sidebar:

        st.title("Navegação")

        page = st.radio(
            "Selecione uma página",
            [
                "Visão geral",
                "Executar benchmark",
                "Resultados",
            ],
        )

        st.divider()

        st.caption("Configuração atual")

        st.write(
            f"Modelo: {os.getenv('LLM_MODEL', 'Não configurado')}"
        )

        st.write(
            f"Snapshots disponíveis: {len(snapshots)}"
        )

    # Seleção do caso congelado
    selected_label = st.selectbox(
        "Issue congelada",
        options=[
            item["label"]
            for item in snapshots
        ],
    )

    selected = next(
        item
        for item in snapshots
        if item["label"] == selected_label
    )

    # Exibe avisos sobre arquivos ignorados
    if errors:

        with st.expander("Avisos sobre snapshots"):

            for error in errors:
                st.warning(error)

    # Direciona para a página selecionada
    if page == "Visão geral":

        render_overview(selected)

    elif page == "Executar benchmark":

        render_execution(selected)

    elif page == "Resultados":

        render_results()


if __name__ == "__main__":
    main()

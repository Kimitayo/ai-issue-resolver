
"""
Interface do AI Issue Resolver.

Etapas:
0. Configuração: escolhe o provedor, modelo e API Key da sessão.
1. Biblioteca: escolhe uma biblioteca cadastrada.
2. Issues: descobre, classifica e permite selecionar uma issue elegível.
3. Orquestração: congela a seleção e executa as três arquiteturas.
4. Resultados: exibe o relatório comparativo do benchmark.

A interface utiliza os serviços e contratos existentes em src/.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from src.common.config import DEFAULT_BUDGET, DEFAULT_SEED
from src.common.llm import create_llm
from src.environments.models import DEFAULT_SANDBOX_IMAGE
from src.selection.catalog import LIBRARIES, get_library
from src.selection.classifier import IssueClassifier
from src.selection.github_client import GitHubClient
from src.selection.metrics import build_selection_metrics, save_selection_metrics
from src.selection.selector import IssueSelector
from src.selection.snapshot import save_selection_snapshot


# ============================================================
# CONFIGURAÇÕES
# ============================================================

RESULTS_DIR = PROJECT_ROOT / "results"
SELECTIONS_DIR = RESULTS_DIR / "selections"
STREAMLIT_RESULTS_DIR = RESULTS_DIR / "streamlit"
MAX_GENERATION_ATTEMPTS = 6

STATE_DEFAULTS = {
    "current_step": 1,
    "library_name": None,
    "seed": DEFAULT_SEED,
    "max_issues_to_classify": 5,
    "model_name": None,
    "selector": None,
    "discovery": None,
    "discovery_elapsed": None,
    "discovery_input_tokens": None,
    "discovery_output_tokens": None,
    "discovery_model_calls": 0,
    "selection": None,
    "selections": [],
    "selected_candidates": [],
    "extra_case_paths": [],
    "selection_metrics": None,
    "snapshot_path": None,
    "selection_metrics_path": None,
    "last_run_dir": None,
}

# Configuração de LLM separada do estado do experimento.
# Assim, "Nova análise" não obriga o usuário a informar a chave novamente.
LLM_STATE_DEFAULTS = {
    "llm_configured": False,
    "llm_provider": None,
    "llm_model": None,
    "llm_api_key": None,
    "llm_base_url": None,
    "setup_provider": "Google Gemini",
    "setup_model": "",
    "setup_api_key": "",
    "setup_base_url": "",
}

PROVIDER_OPTIONS = {
    "Google Gemini": "google",
    "OpenAI": "openai",
    "Anthropic": "anthropic",
    "OpenRouter": "openrouter",
    "Outro provedor compatível com OpenAI (Groq, DeepSeek etc.)": "openai_compatible",
    "Ollama (local)": "ollama",
}

MODEL_PLACEHOLDERS = {
    "google": "Ex.: gemini-3.5-flash-lite",
    "openai": "Ex.: identificador do modelo OpenAI",
    "anthropic": "Ex.: identificador do modelo Anthropic",
    "openrouter": "Ex.: fornecedor/modelo",
    "openai_compatible": "Ex.: identificador do modelo no provedor",
    "ollama": "Ex.: llama3.1",
}


def initialize_state() -> None:
    for defaults in (STATE_DEFAULTS, LLM_STATE_DEFAULTS):
        for key, value in defaults.items():
            if key not in st.session_state:
                st.session_state[key] = (
                    value.copy() if isinstance(value, list) else value
                )


def reset_application() -> None:
    for key, value in STATE_DEFAULTS.items():
        st.session_state[key] = value.copy() if isinstance(value, list) else value
    st.session_state.pop("issue_choices", None)
    st.rerun()


def clear_discovery_data() -> None:
    """Descarta dados de uma descoberta anterior antes de iniciar outra."""
    keys = (
        "selector", "discovery", "discovery_elapsed",
        "discovery_input_tokens", "discovery_output_tokens",
        "discovery_model_calls", "selection", "selection_metrics",
        "snapshot_path", "selection_metrics_path", "last_run_dir",
    )
    for key in keys:
        st.session_state[key] = None

    st.session_state.selections = []
    st.session_state.selected_candidates = []
    st.session_state.extra_case_paths = []
    st.session_state.pop("issue_choices", None)


def render_html(content: str) -> None:
    """Renderiza HTML diretamente para evitar interpretação Markdown."""
    markup = content.strip()
    if hasattr(st, "html"):
        st.html(markup)
    else:
        st.markdown(markup, unsafe_allow_html=True)


# ============================================================
# DESIGN
# ============================================================

def apply_design() -> None:
    css = """
    <style>
    :root {
        --navy:#0B1E2D; --sidebar:#081824; --card:#142D40;
        --teal:#62C6B6; --teal-light:#85DACA;
        --white:#F5F7F8; --muted:#A9BAC6;
        --border:rgba(255,255,255,.11);
    }

    html,body,.stApp,[data-testid="stAppViewContainer"],
    [data-testid="stMain"] { background:var(--navy)!important; color:var(--white); }

    header[data-testid="stHeader"] { background:var(--navy)!important; }

    .block-container {
        width:100%!important; max-width:100%!important;
        /* 3.75rem = altura da barra fixa do Streamlit, que cobria o topo do cabeçalho */
        padding:calc(3.75rem + 24px) clamp(20px,4vw,64px) 48px!important;
        margin:0!important; background:transparent!important;
    }

    [data-testid="stSidebar"] {
        background:linear-gradient(180deg,#081824,#0D2434)!important;
        border-right:1px solid var(--border); min-width:275px;
    }
    [data-testid="stSidebar"]>div:first-child { padding-top:1.5rem; }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color:var(--muted); }
    [data-testid="stSidebar"] [data-testid="stButton"] button {
        width:100%; min-height:45px; text-align:left;
        border-radius:10px; font-weight:650;
        border:1px solid rgba(255,255,255,.08);
        background:rgba(255,255,255,.035); color:#DCE5E9;
    }
    [data-testid="stSidebar"] [data-testid="stButton"] button[kind="primary"] {
        background:rgba(98,198,182,.16)!important;
        color:var(--teal-light)!important; border:1px solid var(--teal)!important;
    }

    h1,h2,h3,h4 { color:var(--white)!important; letter-spacing:-.4px; }
    .stMarkdown p { color:#C2CED7; line-height:1.7; }
    [data-testid="stCaptionContainer"] { color:var(--muted)!important; }
    label { color:#DCE5E9!important; font-weight:550!important; }

    .hero-top {
        display:flex; justify-content:space-between; align-items:center; gap:18px;
        padding-bottom:22px; margin-bottom:22px;
        border-bottom:1px solid var(--border);
    }
    .hero-brand { display:flex; align-items:center; gap:15px; }
    .brand-mark {
        width:52px; height:52px; display:flex; align-items:center;
        justify-content:center; border-radius:15px;
        background:linear-gradient(135deg,var(--teal),#B6D8C5);
        color:var(--navy); font-size:20px; font-weight:850;
    }
    .hero-kicker {
        color:var(--teal); font-size:10px; font-weight:800;
        letter-spacing:2px; margin-bottom:5px;
    }
    .hero-title { color:var(--white); font-size:27px; font-weight:780; }
    .hero-status {
        display:flex; align-items:center; gap:8px; padding:9px 13px;
        border:1px solid rgba(98,198,182,.25); border-radius:30px;
        background:rgba(98,198,182,.08); color:var(--teal);
        font-size:9px; font-weight:750; letter-spacing:1px;
    }
    .status-dot {
        width:8px; height:8px; border-radius:50%; background:var(--teal);
        box-shadow:0 0 10px rgba(98,198,182,.7);
    }
    .hero-description { max-width:900px; color:#AFC0CB; line-height:1.8; margin-bottom:28px; }

    [data-testid="stVerticalBlockBorderWrapper"] {
        background:rgba(255,255,255,.035)!important;
        border:1px solid var(--border)!important; border-radius:14px!important;
    }
    [data-testid="stMetric"] {
        background:linear-gradient(145deg,#18364A,#142D40);
        border:1px solid rgba(255,255,255,.08); padding:15px; border-radius:12px;
    }
    [data-testid="stMetricLabel"] { color:var(--muted)!important; }
    [data-testid="stMetricValue"] { color:var(--teal)!important; font-weight:750; }

    .stSelectbox [data-baseweb="select"]>div,
    [data-testid="stNumberInput"] input,
    [data-testid="stTextInput"] input {
        background:#142D40!important; border:1px solid #365063!important;
        border-radius:9px!important; color:var(--white)!important;
    }
    [data-testid="stButton"] button { min-height:43px; border-radius:9px; font-weight:650; }
    [data-testid="stButton"] button[kind="primary"] {
        background:var(--teal)!important; color:#09202A!important; border:none!important;
    }
    [data-testid="stButton"] button[kind="primary"]:hover { background:var(--teal-light)!important; }
    [data-testid="stExpander"] { background:rgba(255,255,255,.025); border:1px solid var(--border); border-radius:11px; }
    a { color:var(--teal)!important; }
    hr { border-color:var(--border)!important; }

    @media(max-width:700px) {
        .block-container { padding:calc(3.75rem + 14px) 15px 32px!important; }
        .hero-title { font-size:22px; }
        .hero-status { display:none; }
    }
    </style>
    """
    render_html(css)


def render_header() -> None:
    render_html("""
    <div class="hero-top">
      <div class="hero-brand">
        <div class="brand-mark">AI</div>
        <div>
          <div class="hero-kicker">AGENTIC AI · ISSUE RESOLUTION</div>
          <div class="hero-title">AI Issue Resolver</div>
        </div>
      </div>
      <div class="hero-status"><span class="status-dot"></span>EXPERIMENT WORKSPACE</div>
    </div>
    <div class="hero-description">
      Plataforma experimental para <strong>identificação, análise e resolução
      de bugs reais em bibliotecas Python</strong>, comparando Workflow,
      Single Agent e Multi-Agent.
    </div>
    """)


def reset_setup_credentials() -> None:
    """Evita reutilizar chave ou endpoint de outro provedor."""
    st.session_state["setup_api_key"] = ""
    selected = st.session_state.get("setup_provider")
    st.session_state["setup_base_url"] = (
        "http://localhost:11434/v1"
        if selected == "Ollama (local)"
        else ""
    )


def render_llm_setup_step() -> None:
    """Tela inicial para configurar o provedor, o modelo e a credencial."""

    st.title("Configure seu modelo de IA")
    st.write(
        "Antes de iniciar o experimento, escolha o provedor, informe o "
        "identificador do modelo e forneça sua própria credencial."
    )

    with st.container(border=True):
        st.markdown("### Provedor")
        provider_label = st.selectbox(
            "Onde seu modelo está hospedado?",
            options=list(PROVIDER_OPTIONS.keys()),
            key="setup_provider",
            on_change=reset_setup_credentials,
        )
        provider = PROVIDER_OPTIONS[provider_label]

        st.markdown("### Modelo")
        model = st.text_input(
            "Identificador do modelo",
            key="setup_model",
            placeholder=MODEL_PLACEHOLDERS[provider],
            help=(
                "Digite o identificador exatamente como é reconhecido "
                "pelo provedor escolhido."
            ),
        )

        if provider == "ollama":
            st.info(
                "O Ollama é executado localmente e normalmente não exige "
                "uma API Key."
            )
            api_key = "ollama"
            base_url = st.text_input(
                "Endereço do Ollama",
                key="setup_base_url",
                placeholder="http://localhost:11434/v1",
                help="Endereço da API OpenAI-compatible do Ollama.",
            ).strip() or "http://localhost:11434/v1"

        else:
            st.markdown("### Credenciais")
            api_key = st.text_input(
                "API Key",
                key="setup_api_key",
                type="password",
                placeholder="Cole aqui sua chave de API",
                help="A chave não será exibida em texto aberto.",
            ).strip()

            if provider == "openai_compatible":
                base_url = st.text_input(
                    "Base URL do provedor",
                    key="setup_base_url",
                    placeholder="Ex.: https://api.groq.com/openai/v1",
                    help=(
                        "Informe o endpoint compatível com a API OpenAI. "
                        "Exemplos: Groq, DeepSeek, LM Studio ou vLLM."
                    ),
                ).strip()
            else:
                base_url = ""

        st.divider()

        left, right = st.columns([3, 2])
        with left:
            st.caption(
                "A chave fica no estado da sua sessão e não é gravada "
                "no .env ou em arquivos do projeto."
            )
        with right:
            if st.button(
                "Salvar configuração e continuar",
                type="primary",
                use_container_width=True,
            ):
                if not model.strip():
                    st.error("Informe o identificador do modelo.")
                    return

                if provider != "ollama" and not api_key:
                    st.error("Informe a API Key do provedor escolhido.")
                    return

                if provider == "openai_compatible" and not base_url:
                    st.error(
                        "Informe a Base URL do provedor compatível com OpenAI."
                    )
                    return

                st.session_state.llm_provider = provider
                st.session_state.llm_model = model.strip()
                st.session_state.llm_api_key = api_key
                st.session_state.llm_base_url = base_url
                st.session_state.llm_configured = True
                st.session_state.model_name = (
                    f"{provider}::{model.strip()}"
                )
                st.session_state.current_step = 1
                st.rerun()

    st.caption(
        "A conexão será utilizada na primeira classificação ou execução. "
        "Não fazemos uma chamada de teste automática para evitar consumir "
        "sua cota antes do experimento."
    )
    st.warning(
        "Se a aplicação estiver hospedada em um servidor, sua chave será "
        "processada por esse servidor. Utilize somente uma instalação confiável."
    )


# ============================================================
# SIDEBAR — ETAPAS DO FLUXO
# ============================================================

def step_available(step: int) -> bool:
    if step == 1:
        return True
    if step == 2:
        return st.session_state.discovery is not None
    if step == 3:
        return (
            st.session_state.selection is not None
            and st.session_state.snapshot_path is not None
            and st.session_state.selection_metrics_path is not None
        )
    if step == 4:
        return bool(saved_reports())
    return False


def saved_reports() -> list[Path]:
    """Relatórios já gerados em results/ (desta sessão ou de rodadas anteriores), mais recentes primeiro."""
    if not RESULTS_DIR.exists():
        return []
    return sorted(RESULTS_DIR.rglob("report.md"), key=lambda p: p.stat().st_mtime, reverse=True)


def render_sidebar() -> None:
    current = st.session_state.current_step
    steps = [
        (1, "Biblioteca", "Escolha do repositório"),
        (2, "Issues", "Análise e seleção"),
        (3, "Orquestração", "Execução das arquiteturas"),
        (4, "Resultados", "Relatório comparativo"),
    ]

    with st.sidebar:
        st.markdown("## AI Issue Resolver")
        st.caption("Ambiente de experimentação agêntica")
        st.divider()
        st.markdown("#### ETAPAS DO EXPERIMENTO")

        for number, label, description in steps:
            available = step_available(number)
            marker = "✓" if number < current and available else (
                "●" if number == current else "○"
            )
            if st.button(
                f"{marker}   {number:02d}  ·  {label}",
                key=f"sidebar_step_{number}",
                type="primary" if number == current else "secondary",
                disabled=not available,
                use_container_width=True,
            ):
                st.session_state.current_step = number
                st.rerun()
            st.caption(description)

        st.divider()
        if st.session_state.library_name:
            st.markdown("**Biblioteca atual**")
            st.caption(LIBRARIES[st.session_state.library_name].repository)

        if st.session_state.selections:
            numbers = [
                f"#{item.case.issue_number}"
                for item in st.session_state.selections
            ]
            st.markdown("**Issues selecionadas**")
            st.caption(", ".join(numbers))

        if st.session_state.llm_configured:
            st.markdown("**Provedor configurado**")
            st.caption(st.session_state.llm_provider)
            st.markdown("**Modelo configurado**")
            st.caption(st.session_state.llm_model)

        if st.session_state.model_name:
            st.markdown("**Modelo do experimento**")
            st.caption(st.session_state.model_name)

        if st.button(
            "Alterar provedor / modelo",
            key="change_llm_configuration",
            use_container_width=True,
        ):
            # A troca de modelo inicia um novo experimento para evitar
            # misturar métricas produzidas por provedores diferentes.
            for key, value in STATE_DEFAULTS.items():
                st.session_state[key] = (
                    value.copy() if isinstance(value, list) else value
                )
            st.session_state.llm_configured = False
            st.session_state.llm_provider = None
            st.session_state.llm_model = None
            st.session_state.llm_api_key = None
            st.session_state.llm_base_url = None
            st.session_state.setup_api_key = ""
            st.session_state.current_step = 1
            st.rerun()

        st.divider()
        st.caption("As três arquiteturas recebem o mesmo caso e orçamento.")
        if st.button("＋ Nova análise", key="new_analysis", use_container_width=True):
            reset_application()


# ============================================================
# FORMATAÇÃO E MÉTRICAS
# ============================================================

def format_number(value, decimals: int = 0) -> str:
    if value is None:
        return "Não informado"
    return f"{value:,.{decimals}f}" if decimals else f"{value:,}"


def format_currency(value) -> str:
    return "Indisponível" if value is None else f"US$ {value:.6f}"


def render_discovery_metrics() -> None:
    discovery = st.session_state.discovery
    cols = st.columns(4)
    cols[0].metric("Issues abertas", format_number(discovery.total_open_issues))
    cols[1].metric("Estruturalmente válidas", format_number(discovery.structurally_valid_issues))
    cols[2].metric("Classificadas", format_number(discovery.classified_issues))
    cols[3].metric("Elegíveis", format_number(len(discovery.candidates)))


def render_selection_metrics() -> None:
    metrics = st.session_state.selection_metrics
    if metrics is None:
        st.info("Métricas da seleção não disponíveis.")
        return

    st.subheader("Métricas da seleção")
    cols = st.columns(4)
    cols[0].metric("Chamadas ao modelo", format_number(metrics.model_calls))
    cols[1].metric("Tokens de entrada", format_number(metrics.input_tokens))
    cols[2].metric("Tokens de saída", format_number(metrics.output_tokens))
    cols[3].metric("Custo da seleção", format_currency(metrics.cost_usd))
    st.caption(
        f"Modelo: {metrics.model} · Latência: {metrics.latency_seconds:.2f} s · "
        f"Status do custo: {metrics.cost_status}"
    )


# ============================================================
# ETAPA 1 — DESCOBERTA
# ============================================================

def run_discovery(library_name: str, seed: int, max_issues: int) -> None:
    """Executa o IssueSelector real do projeto."""
    clear_discovery_data()

    library = get_library(library_name)
    model_name = (
        f"{st.session_state.llm_provider}::"
        f"{st.session_state.llm_model}"
    )

    with st.spinner("Consultando o GitHub e classificando as issues..."):
        started = time.perf_counter()
        llm = create_llm(
            provider=st.session_state.llm_provider,
            model=st.session_state.llm_model,
            api_key=st.session_state.llm_api_key,
            base_url=st.session_state.llm_base_url,
        )
        classifier = IssueClassifier(llm)
        github_client = GitHubClient(token=os.getenv("GITHUB_TOKEN"))

        selector = IssueSelector(
            github_client=github_client,
            classifier=classifier,
            max_issues_to_classify=max_issues,
        )
        discovery = selector.discover_eligible_issues(library)
        elapsed = time.perf_counter() - started
        input_tokens, output_tokens = classifier.meter.token_usage()
        model_calls = classifier.meter.model_calls

    st.session_state.library_name = library_name
    st.session_state.seed = seed
    st.session_state.max_issues_to_classify = max_issues
    st.session_state.model_name = model_name
    st.session_state.selector = selector
    st.session_state.discovery = discovery
    st.session_state.discovery_elapsed = elapsed
    st.session_state.discovery_input_tokens = input_tokens
    st.session_state.discovery_output_tokens = output_tokens
    st.session_state.discovery_model_calls = model_calls

    # Registra também tentativas sem resultado elegível.
    if discovery.status in {"error", "no_eligible_issue"}:
        metrics = build_selection_metrics(
            repository=library.repository,
            seed=seed,
            selection_status=discovery.status,
            selected_issue_number=None,
            model=model_name,
            latency_seconds=elapsed,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model_calls=model_calls,
            selection_message=discovery.message,
        )
        st.session_state.selection_metrics = metrics
        st.session_state.selection_metrics_path = save_selection_metrics(
            metrics, SELECTIONS_DIR
        )

    st.session_state.current_step = 2
    st.rerun()


def render_library_step() -> None:
    st.title("01. Escolha a biblioteca")
    st.write(
        "Selecione um repositório cadastrado. O seletor consultará as issues "
        "abertas, aplicará filtros estruturais e classificará as candidatas."
    )

    library_names = sorted(LIBRARIES.keys())
    selected_name = st.selectbox(
        "Biblioteca",
        options=library_names,
        format_func=lambda name: f"{name} · {LIBRARIES[name].repository}",
    )
    library = get_library(selected_name)

    with st.container(border=True):
        st.markdown(f"### {library.repository}")
        st.caption(
            f"Python {library.python_version} · "
            f"Testes: {' '.join(library.test_command)}"
        )
        st.write(
            "Somente bibliotecas cadastradas no catálogo do projeto "
            "podem ser selecionadas."
        )

    with st.expander("Configurações da descoberta"):
        seed = st.number_input(
            "Seed registrada",
            min_value=0,
            max_value=999999,
            value=DEFAULT_SEED,
            step=1,
        )
        max_issues = st.number_input(
            "Máximo de issues a classificar",
            min_value=1,
            max_value=10,
            value=5,
            step=1,
        )

    st.info(
        "A classificação utiliza o modelo configurado e pode gerar custos "
        "de API. O conteúdo das issues é tratado como dado não confiável."
    )
    consent = st.checkbox(
        "Estou ciente de que a descoberta utiliza chamadas ao modelo de IA."
    )

    if st.button(
        "Buscar issues elegíveis",
        type="primary",
        use_container_width=True,
        disabled=not consent,
    ):
        try:
            run_discovery(selected_name, int(seed), int(max_issues))
        except Exception as exc:
            st.error(f"Não foi possível iniciar a descoberta: {exc}")


# ============================================================
# ETAPA 2 — SELEÇÃO HUMANA DA ISSUE
# ============================================================

def render_candidate_details(candidate) -> None:
    st.subheader(f"#{candidate.issue_number} · {candidate.title}")

    if candidate.html_url:
        st.markdown(f"[Abrir issue original no GitHub]({candidate.html_url})")

    cols = st.columns(3)
    cols[0].metric("Categoria", candidate.category)
    cols[1].metric("Complexidade", candidate.complexity)
    cols[2].metric("Versão afetada", candidate.affected_ref)

    st.markdown("**Motivo da elegibilidade**")
    st.write(candidate.selection_reason)
    st.caption("Labels: " + (", ".join(candidate.labels) or "Nenhuma"))

    with st.expander("Descrição original da issue"):
        st.text_area(
            "Conteúdo recebido do GitHub",
            value=candidate.description or "",
            height=190,
            disabled=True,
            key=f"issue_description_{candidate.issue_number}",
        )

    with st.expander("Critérios de elegibilidade"):
        criteria = [
            ("Comportamento esperado claro", candidate.expected_behavior_clear),
            ("Passos de reprodução claros", candidate.reproduction_steps_clear),
            ("Escopo localizado", candidate.localized_scope),
            ("Compatível com Linux, Docker e Pytest", candidate.linux_docker_pytest_compatible),
            ("Não depende de serviço externo", not candidate.requires_external_service),
            ("Não depende de hardware", not candidate.requires_hardware),
            ("Não depende de segredos", not candidate.requires_secrets),
            ("Não depende de rede nos testes", not candidate.requires_network_during_tests),
        ]
        left, right = st.columns(2)
        for index, (label, passed) in enumerate(criteria):
            with (left if index % 2 == 0 else right):
                st.write(f"{'✓' if passed else '✗'} {label}")


def confirm_issue_selection(issue_numbers: list[int]) -> None:
    """Registra uma ou mais escolhas humanas e congela cada caso."""
    if not issue_numbers:
        raise ValueError("Selecione pelo menos uma issue.")

    library = get_library(st.session_state.library_name)
    selector = st.session_state.selector
    discovery = st.session_state.discovery
    seed = st.session_state.seed

    selections = [
        selector.select_candidate(
            library=library,
            discovery=discovery,
            issue_number=number,
            seed=seed,
        )
        for number in issue_numbers
    ]

    candidates_by_number = {
        item.issue_number: item
        for item in discovery.candidates
    }
    selected_candidates = [
        candidates_by_number[number]
        for number in issue_numbers
    ]

    # O primeiro snapshot é a entrada principal do CLI.
    snapshot_path = save_selection_snapshot(
        library=library,
        selection=selections[0],
        output_dir=SELECTIONS_DIR,
    )

    # Os demais snapshots preservam a seleção auditável.
    # O CLI recebe os respectivos IssueCase por meio de --case.
    additional_cases_dir = SELECTIONS_DIR / "additional_cases"
    additional_cases_dir.mkdir(parents=True, exist_ok=True)
    extra_case_paths = []

    for item in selections[1:]:
        case = item.case

        # Também salva o snapshot completo de cada seleção.
        save_selection_snapshot(
            library=library,
            selection=item,
            output_dir=SELECTIONS_DIR,
        )

        case_path = additional_cases_dir / (
            f"{case.case_id}-seed-{seed}.json"
        )
        content = case.model_dump_json(indent=2)

        if case_path.exists():
            existing = case_path.read_text(encoding="utf-8")
            if existing != content:
                raise FileExistsError(
                    f"Já existe um caso diferente em {case_path}"
                )
        else:
            case_path.write_text(content, encoding="utf-8")

        extra_case_paths.append(case_path)

    selected_numbers_text = ", ".join(
        f"#{number}" for number in issue_numbers
    )

    # A descoberta/classificação é compartilhada pelo conjunto.
    # O CLI valida esta métrica contra o primeiro caso do snapshot.
    metrics = build_selection_metrics(
        repository=library.repository,
        seed=seed,
        selection_status=selections[0].status,
        selected_issue_number=selections[0].case.issue_number,
        model=st.session_state.model_name,
        latency_seconds=st.session_state.discovery_elapsed,
        input_tokens=st.session_state.discovery_input_tokens,
        output_tokens=st.session_state.discovery_output_tokens,
        model_calls=st.session_state.discovery_model_calls,
        selection_message=(
            f"Seleção manual dos casos: {selected_numbers_text}"
        ),
    )
    metrics_path = save_selection_metrics(metrics, SELECTIONS_DIR)

    st.session_state.selection = selections[0]
    st.session_state.selections = selections
    st.session_state.selected_candidates = selected_candidates
    st.session_state.extra_case_paths = extra_case_paths
    st.session_state.selection_metrics = metrics
    st.session_state.snapshot_path = snapshot_path
    st.session_state.selection_metrics_path = metrics_path
    st.session_state.current_step = 3
    st.rerun()


def render_issue_step() -> None:
    st.title("02. Issues elegíveis")
    discovery = st.session_state.discovery

    if discovery is None:
        st.warning("Nenhuma descoberta foi realizada.")
        return

    st.write(discovery.message)
    render_discovery_metrics()

    if discovery.status != "completed":
        if discovery.status == "no_eligible_issue":
            st.warning("Nenhuma issue atendeu aos critérios de elegibilidade.")
        else:
            st.error(discovery.message)

        if st.button("Voltar para a biblioteca"):
            st.session_state.current_step = 1
            st.rerun()
        return

    candidates = {item.issue_number: item for item in discovery.candidates}
    st.divider()
    st.subheader("Escolha as issues que entrarão no benchmark")
    st.caption(
        "Você pode selecionar uma ou mais issues. Cada issue selecionada "
        "será executada pelas três arquiteturas, permitindo comparar "
        "Workflow, Single Agent e Multi-Agent sobre os mesmos casos."
    )

    issue_numbers = st.multiselect(
        "Issues elegíveis",
        options=list(candidates),
        format_func=lambda number: (
            f"#{number} · {candidates[number].title}"
        ),
        key="issue_choices",
    )

    if issue_numbers:
        st.markdown("#### Issues selecionadas para o experimento")
        for number in issue_numbers:
            candidate = candidates[number]
            with st.expander(
                f"#{candidate.issue_number} · {candidate.title}",
                expanded=(len(issue_numbers) == 1),
            ):
                render_candidate_details(candidate)
    else:
        st.info("Selecione pelo menos uma issue para continuar.")

    st.divider()
    left, right = st.columns(2)
    with left:
        if st.button("Voltar", use_container_width=True):
            st.session_state.current_step = 1
            st.rerun()
    with right:
        if st.button(
            f"Confirmar {len(issue_numbers)} issue(s) e continuar",
            type="primary",
            use_container_width=True,
            disabled=not issue_numbers,
        ):
            try:
                confirm_issue_selection(
                    [int(number) for number in issue_numbers]
                )
            except Exception as exc:
                st.error(f"Não foi possível congelar a seleção: {exc}")


# ============================================================
# DOCKER E EXECUÇÃO DO BENCHMARK
# ============================================================

def check_docker() -> tuple[bool, str]:
    if shutil.which("docker") is None:
        return False, "Docker não foi encontrado no PATH."

    try:
        engine = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if engine.returncode != 0:
            return False, "Docker Engine não está disponível."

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
                "Construa-a com: docker build -t "
                f"{DEFAULT_SANDBOX_IMAGE} -f docker/Dockerfile docker/"
            )

        return True, "Docker Engine e imagem de sandbox disponíveis."
    except subprocess.TimeoutExpired:
        return False, "Tempo esgotado ao verificar o Docker."
    except OSError as exc:
        return False, f"Falha ao consultar Docker: {exc}"


def execute_benchmark(
    max_attempts: int,
    max_tool_calls: int,
    max_seconds: int,
    max_tokens: int,
    max_generation_attempts: int,
) -> None:
    """
    Chama src.experiment, que executa as três arquiteturas sobre o
    mesmo conjunto de casos, com orçamento comum, workspaces
    independentes e avaliação por rubricas/testes gerados antes
    da resolução.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_dir = STREAMLIT_RESULTS_DIR / f"run_{timestamp}"

    command = [
        sys.executable, "-u", "-m", "src.experiment",
        "--out", str(output_dir),
        "--snapshot", str(st.session_state.snapshot_path),
        "--selection-metrics", str(st.session_state.selection_metrics_path),
        "--backend", "docker",
        "--max-attempts", str(max_attempts),
        "--max-tool-calls", str(max_tool_calls),
        "--max-seconds", str(max_seconds),
        "--max-tokens", str(max_tokens),
        "--max-generation-attempts", str(max_generation_attempts),
    ]

    # Cada caso adicional é passado ao CLI pelo argumento repetível --case.
    for case_path in st.session_state.extra_case_paths:
        command.extend(["--case", str(case_path)])

    environment = os.environ.copy()
    environment["PYTHONUNBUFFERED"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"

    # As credenciais são passadas somente ao subprocesso deste usuário.
    # Não alteramos os.environ global do servidor Streamlit.
    environment["LLM_PROVIDER"] = st.session_state.llm_provider
    environment["LLM_MODEL"] = st.session_state.llm_model
    environment["LLM_API_KEY"] = st.session_state.llm_api_key or ""
    environment["LLM_BASE_URL"] = st.session_state.llm_base_url or ""

    logs: list[str] = []
    log_placeholder = st.empty()

    try:
        with st.status(
            "Executando Workflow, Single Agent e Multi-Agent...",
            expanded=True,
        ) as status:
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

            if process.stdout is not None:
                for line in process.stdout:
                    logs.append(line.rstrip())
                    log_placeholder.code(
                        "\n".join(logs[-150:]),
                        language="text",
                    )

            return_code = process.wait()

            if return_code != 0:
                status.update(
                    label="Falha na execução do benchmark",
                    state="error",
                    expanded=True,
                )
                st.error(f"O processo terminou com código {return_code}.")
                st.code("\n".join(logs[-100:]), language="text")
                return

            report_path = output_dir / "report.md"
            if not report_path.exists():
                status.update(
                    label="Relatório não encontrado",
                    state="error",
                    expanded=True,
                )
                st.error("A execução terminou, mas report.md não foi gerado.")
                return

            status.update(
                label="Benchmark concluído com sucesso",
                state="complete",
                expanded=False,
            )

        st.session_state.last_run_dir = str(output_dir)
        st.session_state.current_step = 4
        st.rerun()

    except Exception as exc:
        st.error(f"Não foi possível executar o benchmark: {exc}")


# ============================================================
# ETAPA 3 — ORQUESTRAÇÃO
# ============================================================

def render_security_controls() -> None:
    with st.expander("Segurança, isolamento e aprovação humana"):
        st.markdown(
            """
            - O conteúdo das issues é tratado como dado não confiável.
            - O seletor aplica filtros estruturais e política de elegibilidade.
            - O usuário confirma manualmente as issues antes da execução.
            - Os resolvedores recebem ferramentas limitadas ao workspace.
            - As arquiteturas executam em workspaces Docker independentes.
            - Rubricas e testes privados são preparados antes da resolução
              e não são entregues aos resolvedores.
            - O sistema não publica automaticamente patches ou pull requests.
            """
        )


def render_orchestration_step() -> None:
    st.title("03. Orquestração")

    selections = st.session_state.selections
    candidates = st.session_state.selected_candidates

    if not selections or not candidates:
        st.warning("Confirme pelo menos uma issue antes da orquestração.")
        return

    st.success(
        f"{len(selections)} issue(s) aprovada(s) pelo usuário "
        "e congelada(s) para o experimento."
    )

    for item, candidate in zip(selections, candidates):
        case = item.case
        with st.container(border=True):
            st.markdown(f"### #{case.issue_number} · {case.title}")
            st.caption(case.repository)
            st.write(candidate.selection_reason)
            cols = st.columns(3)
            cols[0].metric("Seed", str(case.seed))
            cols[1].metric("Versão Python", case.python_version)
            cols[2].metric("Método", item.selection_method)
            st.caption(f"Commit congelado: {case.base_commit}")

    st.caption(
        "Todas as issues selecionadas serão submetidas às três arquiteturas."
    )
    st.caption(
        "Lista de issues elegíveis preservada no snapshot principal: "
        + ", ".join(
            f"#{number}"
            for number in selections[0].eligible_issue_numbers
        )
    )

    render_selection_metrics()
    st.divider()
    st.subheader("Arquiteturas do experimento")

    cols = st.columns(3)
    architectures = [
        ("01 · Workflow", "Fluxo fixo com etapas e decisões predefinidas."),
        ("02 · Single Agent", "Um agente conduz investigação e resolução."),
        ("03 · Multi-Agent", "Supervisor coordena agentes especialistas."),
    ]
    for col, (name, description) in zip(cols, architectures):
        with col:
            with st.container(border=True):
                st.markdown(f"**{name}**")
                st.caption(description)

    st.info(
        "As três arquiteturas receberão os mesmos casos e orçamento. "
        "Cada uma executará em workspaces independentes preparados "
        "a partir do commit correspondente."
    )
    render_security_controls()

    st.divider()
    st.subheader("Orçamento computacional comum")
    st.caption("Os mesmos limites serão aplicados às três arquiteturas.")

    left, right = st.columns(2)
    with left:
        max_attempts = st.number_input(
            "Tentativas de implementação",
            min_value=1, max_value=10,
            value=DEFAULT_BUDGET.max_attempts,
            step=1, key="budget_attempts",
        )
        max_tool_calls = st.number_input(
            "Chamadas de ferramentas",
            min_value=1, max_value=100,
            value=DEFAULT_BUDGET.max_tool_calls,
            step=1, key="budget_tool_calls",
        )
        max_generation_attempts = st.number_input(
            "Tentativas de geração das rubricas",
            min_value=1, max_value=20,
            value=MAX_GENERATION_ATTEMPTS,
            step=1, key="budget_generation",
        )
    with right:
        max_seconds = st.number_input(
            "Tempo máximo por arquitetura (segundos)",
            min_value=60, max_value=3600,
            value=DEFAULT_BUDGET.max_seconds,
            step=60, key="budget_seconds",
        )
        max_tokens = st.number_input(
            "Tokens máximos por arquitetura",
            min_value=10000, max_value=1000000,
            value=DEFAULT_BUDGET.max_tokens,
            step=10000, key="budget_tokens",
        )

    st.caption(
        "Geração de rubricas e avaliação são etapas separadas e "
        "também aparecem no relatório de métricas."
    )
    st.warning(
        "A execução realiza chamadas reais ao modelo e pode gerar custos de API."
    )
    confirmed = st.checkbox(
        "Confirmo a execução das três arquiteturas e estou ciente "
        "dos possíveis custos de API."
    )

    left, right = st.columns(2)
    with left:
        if st.button("Voltar para as issues", use_container_width=True):
            st.session_state.current_step = 2
            st.rerun()
    with right:
        if st.button(
            "Iniciar orquestração",
            type="primary",
            use_container_width=True,
            disabled=not confirmed,
        ):
            available, message = check_docker()
            if not available:
                st.error(message)
            else:
                st.success(message)
                execute_benchmark(
                    max_attempts=int(max_attempts),
                    max_tool_calls=int(max_tool_calls),
                    max_seconds=int(max_seconds),
                    max_tokens=int(max_tokens),
                    max_generation_attempts=int(max_generation_attempts),
                )


# ============================================================
# ETAPA 4 — RESULTADOS
# ============================================================

def render_results_step() -> None:
    st.title("04. Resultados")

    reports = saved_reports()
    if not reports:
        st.warning("Ainda não existe nenhum relatório em results/.")
        return

    # Execução desta sessão vem selecionada; rodadas anteriores (ex.: os 3 casos) ficam na lista.
    run_dirs = [path.parent for path in reports]
    current = st.session_state.last_run_dir
    default = next((i for i, d in enumerate(run_dirs) if str(d) == str(current)), 0)
    run_dir = st.selectbox(
        "Relatório",
        run_dirs,
        index=default,
        format_func=lambda d: str(d.relative_to(RESULTS_DIR)),
    )
    report_path = run_dir / "report.md"

    report = report_path.read_text(encoding="utf-8")

    st.success("As três arquiteturas foram executadas e avaliadas.")
    st.caption(
        "O relatório apresenta taxa de acerto, tokens, latência, custo "
        "e resultados por arquitetura."
    )

    st.download_button(
        "Baixar relatório Markdown",
        data=report,
        file_name="ai-issue-resolver-report.md",
        mime="text/markdown",
        use_container_width=True,
    )

    st.divider()
    st.subheader("Relatório comparativo")
    st.markdown(report)

    st.caption(f"Diretório da execução: {run_dir}")
    st.info(
        "Os resultados devem alimentar o README técnico e os slides. "
        "A apresentação também deve discutir falhas, limitações e "
        "a justificativa da arquitetura escolhida."
    )

    if st.button(
        "＋ Iniciar nova análise",
        type="primary",
        use_container_width=True,
    ):
        reset_application()


# ============================================================
# MAIN
# ============================================================

def main() -> None:
    st.set_page_config(
        page_title="AI Issue Resolver",
        page_icon="🧩",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    load_dotenv(PROJECT_ROOT / ".env")
    initialize_state()
    apply_design()

    if st.session_state.llm_configured:
        render_sidebar()
    else:
        # A primeira tela usa o mesmo tema, mas ainda não mostra as etapas.
        render_html(
            "<style>"
            "[data-testid='stSidebar'] { display: none !important; }"
            "</style>"
        )

    render_header()

    if not st.session_state.llm_configured:
        render_llm_setup_step()
        return

    step = st.session_state.current_step

    if step == 1:
        render_library_step()
    elif step == 2:
        render_issue_step()
    elif step == 3:
        render_orchestration_step()
    elif step == 4:
        render_results_step()
    else:
        st.session_state.current_step = 1
        st.rerun()


if __name__ == "__main__":
    main()

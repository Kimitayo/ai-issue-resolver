
"""
Leitura e normalização do resumo do pytest -rA.

Remove códigos ANSI e padroniza separadores de caminhos,
garantindo compatibilidade entre Windows, Linux e macOS.
"""

import re


# Remove códigos ANSI de cores e formatação do terminal.
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


# Formatos esperados:
# PASSED arquivo.py::teste
# FAILED arquivo.py::teste - Erro: mensagem
# ERROR arquivo.py
REPORT_LINE = re.compile(
    r"^(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS) "
    r"(\S+)(?: - (.*))?$"
)


def parse_report(output: str) -> dict[str, tuple[str, str]]:
    """
    Converte a saída do pytest em um dicionário de resultados.

    Normaliza caminhos do Windows (\\) para o formato universal (/),
    evitando divergências nos identificadores dos testes.
    """

    # Remove cores e formatação ANSI.
    clean_output = ANSI_ESCAPE.sub("", output)

    report = {}

    for line in clean_output.splitlines():
        line = line.strip()

        if match := REPORT_LINE.match(line):

            # Extrai o identificador do teste.
            node_id = match.group(2)

            # Normaliza separadores de caminho do Windows.
            node_id = node_id.replace("\\", "/")

            report[node_id] = (
                match.group(1),
                match.group(3) or "",
            )

    return report

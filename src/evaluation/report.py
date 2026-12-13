
"""Leitura do resumo do pytest -rA.

Remove códigos ANSI antes de interpretar os resultados,
permitindo executar o avaliador em Windows, Linux e macOS.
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
    """Converte a saída do pytest em um dicionário de resultados."""

    # Primeiro remove cores e formatação ANSI.
    clean_output = ANSI_ESCAPE.sub("", output)

    report = {}

    for line in clean_output.splitlines():
        line = line.strip()

        if match := REPORT_LINE.match(line):
            report[match.group(2)] = (
                match.group(1),
                match.group(3) or "",
            )

    return report

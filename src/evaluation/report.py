"""Leitura do resumo do `pytest -rA`, formato combinado com o executor do integrante 2."""
import re

# "PASSED a.py::t", "FAILED a.py::t - Erro: msg", "ERROR a.py" (erro de coleta)
REPORT_LINE = re.compile(r'^(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS) (\S+)(?: - (.*))?$')


def parse_report(output: str) -> dict[str, tuple[str, str]]:
    """node id (ou arquivo, em erro de coleta) -> (status, mensagem)."""
    report = {}
    for line in output.splitlines():
        if m := REPORT_LINE.match(line.strip()):
            report[m.group(2)] = (m.group(1), m.group(3) or '')
    return report

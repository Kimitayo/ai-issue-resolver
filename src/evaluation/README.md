# src/evaluation (integrante 5)

Implementa `Evaluator` (`src/common/contracts.py`) em `IssueEvaluator`.

| Arquivo | Papel |
|---|---|
| `generator.py` | `generate`: pede a proposta (critérios + testes) ao `Proposer`, valida no código original, refaz com feedback até o limite e congela. Caso sem prova confiável levanta `InvalidCaseError` com os motivos. |
| `store.py` | Congela em `private_eval/<case_id>/` (fora do git, pasta 700, arquivos 400) rubrica, bundle e manifesto; relê conferindo os hashes. |
| `evaluator.py` | `evaluate`: confere integridade, segurança do diff, aplica o patch num workspace novo, roda testes privados e a baseline pública. |
| `scoring.py` | Nota = soma(peso × score); `passed` só com os três gates e score 1 em todo critério obrigatório. |
| `report.py` | Lê o resumo do `pytest -rA` devolvido pelo executor. |
| `agents.py` | `GeminiProposer` (laço ReAct com ferramentas só de leitura + saída estruturada) e `GeminiJudge`; `LLMMeter` soma tokens. |
| `metrics.py` | Custo pela tabela de preços datada, taxa de acerto, resumo por arquitetura, custo por etapa e tabelas em markdown. |
| `demo.py` | `python -m src.evaluation.demo`: gera com o Gemini e avalia três patches de exemplo. |

## Regras

- **Reprodução válida:** o teste falha no original (FAILED, não erro de coleta) com a falha esperada na mensagem. Os demais testes mapeados passam no original.
- **Baseline pública:** testes públicos que passam em duas execuções no original; instáveis ficam de fora.
- **`failed`:** problema do patch (ausente, não aplica, quebra teste, altera ou apaga teste existente, `conftest.py`, config do pytest ou `.github/`). Teste **novo** é permitido, inclusive acrescentado a um arquivo de teste existente.
- **`invalid_evaluation`:** problema do avaliador (hash, caso ou rubrica divergente, executor sem saída, critério `judge` obrigatório sem juiz). O motivo vai na `evidence` de cada critério.
- **Juiz (`GeminiJudge`):** só para critérios `judge`, depois que o patch aplicou, sem saber a arquitetura; nota 0/0,5/1 e 0 se não citar evidência. Sem juiz: critério opcional recebe 0 com evidência explícita.

## Contrato combinado com o executor (integrante 2)

`run_tests` e `run_private_tests` devolvem em `output` o texto do `pytest -rA` (linhas `PASSED arquivo::teste`, `FAILED arquivo::teste - Erro: msg`, `ERROR arquivo`) e `exit_code` não nulo quando o pytest rodou. Rodar com `COLUMNS` largo (ex.: 10000): o pytest corta a linha do resumo na largura do terminal e o motivo da falha some (`ZeroDivisionErr...`). Testes privados rodam fora da área editável, com o código do workspace no `PYTHONPATH`.

## Rodar

```bash
python -m pytest tests/evaluation -v
```

`tests/evaluation/fake_tools.py` traz `FakeEvaluationTools`, que roda pytest de verdade sobre `fixtures/library` sem Docker (não isola nada; só para a fixture).

## Status

Integrado ao sandbox Docker via `SandboxEnvironmentManager` (`src/environments/adapter.py`) e validado ponta a ponta sobre `psf/requests#7661` com as três arquiteturas (`python -m src.experiment --out results`).

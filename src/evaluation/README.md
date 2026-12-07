# src/evaluation (integrante 5)

Implementa `Evaluator` (`src/common/contracts.py`) em `IssueEvaluator`.

| Arquivo | Papel |
|---|---|
| `generator.py` | `generate`: pede a proposta (critérios + testes) ao `Proposer`, valida no código original, refaz com feedback até o limite e congela. Caso sem prova confiável levanta `InvalidCaseError` com os motivos. |
| `store.py` | Congela em `private_eval/<case_id>/` (fora do git, pasta 700, arquivos 400) rubrica, bundle e manifesto; relê conferindo os hashes. |
| `evaluator.py` | `evaluate`: confere integridade, segurança do diff, aplica o patch num workspace novo, roda testes privados e a baseline pública. |
| `scoring.py` | Nota = soma(peso × score); `passed` só com os três gates e score 1 em todo critério obrigatório. |
| `report.py` | Lê o resumo do `pytest -rA` devolvido pelo executor. |

## Regras

- **Reprodução válida:** o teste falha no original (FAILED, não erro de coleta) com a falha esperada na mensagem. Os demais testes mapeados passam no original.
- **Baseline pública:** testes públicos que passam em duas execuções no original; instáveis ficam de fora.
- **`failed`:** problema do patch (ausente, não aplica, quebra teste, altera teste existente, `conftest.py`, config do pytest ou `.github/`). Teste **novo** é permitido.
- **`invalid_evaluation`:** problema do avaliador (hash, caso ou rubrica divergente, executor sem saída, critério `judge` obrigatório sem juiz). O motivo vai na `evidence` de cada critério.
- **Sem juiz LLM ainda:** critério `judge` opcional recebe 0 com evidência explícita.

## Contrato combinado com o executor (integrante 2)

`run_tests` e `run_private_tests` devolvem em `output` o texto do `pytest -rA` (linhas `PASSED arquivo::teste`, `FAILED arquivo::teste - Erro: msg`, `ERROR arquivo`) e `exit_code` não nulo quando o pytest rodou. Testes privados rodam fora da área editável, com o código do workspace no `PYTHONPATH`.

## Rodar

```bash
python -m pytest tests/evaluation -v
```

`tests/evaluation/fake_tools.py` traz `FakeEvaluationTools`, que roda pytest de verdade sobre `fixtures/library` sem Docker (não isola nada; só para a fixture).

## Pendente

Proposer com LLM (agente que lê issue e código), juiz LLM, tokens e custo da geração e do juiz, consolidação das métricas das três arquiteturas.

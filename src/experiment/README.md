# src/experiment (orquestrador)

Roda o experimento de ponta a ponta: para cada caso, gera e congela a rubrica uma vez, resolve com cada arquitetura num workspace novo (só ferramentas públicas, mesmo orçamento) e avalia cada resultado num workspace de avaliação novo. Uma arquitetura por vez, para a latência não sofrer interferência.

```bash
python -m src.experiment --out results   # precisa de LLM_MODEL e GOOGLE_API_KEY no .env
```

Saídas: `results/runs/<caso>__<arquitetura>.json` (uma execução por arquivo; se já existir, não roda de novo) e `results/report.md` (tabelas do README). Rubricas e testes privados ficam em `private_eval/` (fora do git).

| Arquivo | Papel |
|---|---|
| `runner.py` | `run_experiment(cases, env, resolvers, evaluator, budget, out_dir, model)`. Todas as peças são injetadas. |
| `placeholders.py` | `FixtureEnvironmentManager` e `PublicTools`: ambiente falso sobre a fixture, até o integrante 2 entregar. |
| `__main__.py` | Monta as peças reais disponíveis hoje e os placeholders. |

## Placeholders: o que trocar quando cada parte ficar pronta

Procure por `PLACEHOLDER(integrante N)` no código.

- [x] **Integrante 1 · seleção:** integrado via snapshot congelado (`fixtures/selections/psf-requests-issue-7661-seed-42.json`) e métricas da seleção em `other_stages`.
- [x] **Integrante 2 · ambiente:** integrado via `SandboxEnvironmentManager` (`src/environments/adapter.py`), adaptando o sandbox Docker do Integrante 2 aos protocolos de `src/common/contracts.py` (`pytest -rA`, `COLUMNS=10000`, `apply_patch` seguro e `/private_tests:ro` fora do workspace).
- [x] **Integrante 3 · workflow e agente único:** incluídos com o mesmo Gemini. Veja [arquiteturas e demo](../architectures/README.md).
- [x] **Integrante 4 · multiagente:** já ligado.
- [x] **Integrante 5 · avaliação:** gerador e juiz Gemini, avaliador e métricas.

## Primeira execução real (2026-12-12, fixture `average`, só multiagente)

O multiagente achou o patch certo na primeira tentativa, mas continuou tentando porque a fixture não tem testes públicos: `run_tests` devolve "no tests ran" (exit 5) e o Testador trata isso como reprovado. Estourou o orçamento de tokens (≈ 42 mil de 40 mil, 165 s, US$ 0,09) e terminou `budget_exceeded`, que pela regra do grupo conta como falha, mesmo com o patch correto. Em bibliotecas reais haverá testes públicos, mas vale o Testador distinguir "nenhum teste coletado" de "teste falhou".

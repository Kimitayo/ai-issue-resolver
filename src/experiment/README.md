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

- [ ] **Integrante 1 · seleção:** em `__main__.py`, trocar a fixture `fixtures/issue.json` pela lista congelada do `Selector.select(library, DEFAULT_SEED)`. Mandar também latência e tokens da seleção, que entram em `stage_costs(..., other_stages={'seleção': [...]})`.
- [ ] **Integrante 2 · ambiente:** em `__main__.py`, trocar `FixtureEnvironmentManager` pelo `EnvironmentManager` real. Requisitos da avaliação: `run_tests` e `run_private_tests` com o texto do `pytest -rA`, `COLUMNS` largo e `exit_code` preenchido; testes privados fora da área editável; `private_eval/` fora dos contêineres dos resolvedores; `tools()` só com as 6 ferramentas públicas; timeout de verdade (hoje o tempo só é checado depois que o resolver termina).
- [ ] **Integrante 3 · workflow e agente único:** em `__main__.py`, acrescentar `'workflow'` e `'single_agent'` ao dicionário `resolvers`, com o mesmo `llm`. Devolver `ResolutionResult` com tokens reais e `cost_usd=None` (o custo é calculado na consolidação).
- [x] **Integrante 4 · multiagente:** já ligado. Achado da primeira execução real, abaixo.
- [x] **Integrante 5 · avaliação:** gerador e juiz Gemini, avaliador e métricas.

## Primeira execução real (2026-12-12, fixture `average`, só multiagente)

O multiagente achou o patch certo na primeira tentativa, mas continuou tentando porque a fixture não tem testes públicos: `run_tests` devolve "no tests ran" (exit 5) e o Testador trata isso como reprovado. Estourou o orçamento de tokens (≈ 42 mil de 40 mil, 165 s, US$ 0,09) e terminou `budget_exceeded`, que pela regra do grupo conta como falha, mesmo com o patch correto. Em bibliotecas reais haverá testes públicos, mas vale o Testador distinguir "nenhum teste coletado" de "teste falhou".

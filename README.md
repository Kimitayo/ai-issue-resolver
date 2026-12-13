# AI Issue Resolver — base de integração v0.1

Sistema experimental de resolução de issues. Esta base contém contratos, fixture e mocks, não agentes reais nem sandbox de produção.

## Início rápido (Python 3.12 recomendado)

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
```

## Divisão e interfaces

| Pessoa | Branch | Pastas | Entrada / saída |
|---|---|---|---|
| 1 | feature/issue-selector | src/selection | Selector.select(Library, seed) -> IssueCase |
| 2 | feature/sandbox-tools | src/environments, src/tools, src/security, docker | EnvironmentManager e WorkspaceTools |
| 3 | feature/workflow-single | src/architectures/workflow, src/architectures/single_agent | Resolver.resolve(case, tools, budget) -> ResolutionResult |
| 4 | feature/multi-agent | src/architectures/multi_agent | mesmo Resolver |
| 5 | feature/evaluation | src/evaluation | Evaluator.generate e Evaluator.evaluate |

Cada pessoa implementa os protocolos em src/common/contracts.py, adiciona seus testes e não muda contratos sem acordo coletivo. Não é necessário herdar Protocol; basta respeitar assinaturas. Use fixture e MockTools para desenvolvimento. Os mocks não aprovam testes nem representam execução real.

## Fluxo comum

```mermaid
flowchart TD
  U[Usuário escolhe biblioteca] --> S[Agente seletor: política fixa]
  S --> F[Congelar issue, seed, commit e ambiente]
  F --> E[Preparar ambiente original]
  E --> R[Agente gera rubricas e testes antes da resolução]
  R --> V[Validar e congelar critérios privados]
  V --> W[Workflow]
  V --> A[Agente único]
  V --> M[Multiagente]
  W --> J[Avaliador independente]
  A --> J
  M --> J
  J --> O[Métricas e relatório]
```

## Regras de integração

- Proposta inicial: issues abertas simples em bibliotecas Python permitidas. Grupo deve confirmar. Casos históricos são opcionais; preparação privilegiada pode localizar commit antigo, nunca enviar PR de correção ao agente.
- Seletor classifica candidatos segundo política fixa (bug/regressão, baixo escopo, descrição suficiente, testável, sem feature, sem serviços externos obrigatórios). Seleção por seed sobre IDs ordenados; persistir lista, issue e SHA exato. Não refazer seleção para cada arquitetura.
- Cada arquitetura começa de uma cópia limpa independente no mesmo commit e ambiente. Registrar versão do modelo e orçamento comum. Custos/latência da seleção e avaliação separados da resolução; também relatar totais de ponta a ponta.
- Gerador de rubricas recebe a issue antes da resolução e gera critérios, pesos e testes sem elaboração humana. Validar esquema e execução: reprodução falha pelo motivo esperado antes da correção; verificar baseline de regressão. Caso inválido fica fora do benchmark antes das três execuções e é registrado.
- Rubricas e testes ocultos ficam em armazenamento privado do avaliador, congelados por ID/hash. O resolver recebe apenas IssueCase, ferramentas e Budget. Avaliador final aplica os mesmos critérios sem alterá-los; usar testes reais, não somente opinião do LLM. Reaplicar patch em ambiente limpo; testes obrigatórios, ausência de novas regressões e segurança são gates. Não aceitar score alto como substituto.
- WorkspaceTools trabalha apenas em sandbox de um caso; sem shell arbitrário, segredos, acesso à rede durante resolução ou ao Docker socket. Validar caminhos e alvos de teste. Docker não garante isolamento por si só: usar usuário não privilegiado, limites, mounts restritos e worker separado. Instalação de dependências também executa código não confiável; preparar em ambiente isolado.
- Métricas ausentes são null, não zero. Taxa de acerto = casos aprovados / casos válidos executados, incluindo falhas e timeouts; reportar casos inválidos separadamente.
- Não publicar patches automaticamente. Interface, deploy, README técnico e slides são coletivos. Escolher arquitetura final pelos resultados.

## Critério de entrega de cada módulo

1. Seletor: biblioteca -> caso válido com justificativa, seed e commit fixo; testar filtros e lista vazia.
2. Ambiente: criar duas cópias isoladas, ler/editar/testar/gerar diff e limpar; verificar bloqueios e limites.
3. Workflow e agente único: mesma entrada e ferramentas; fluxo fixo vs escolha adaptativa; resultado estruturado, limites e logs.
4. Multiagente: supervisor roteia especialistas com ferramentas comuns; termina dentro do orçamento, retorna mesmo contrato.
5. Avaliação: gerar e congelar rubricas automaticamente, validar testes, distinguir patches bons e ruins e calcular métricas. Nunca confiar no status declarado pelo resolver.

## Referências da disciplina

Notebook 03 (contrato tipado), 04 (tools), 09 (topologia de workflow), 10 (loop de agente), 15 (trace e avaliação comum), 17 (supervisor). O enunciado exige três arquiteturas com mesmas ferramentas e casos, acerto, tokens, latência e custo, segurança, interface e deploy. Esta base ainda não implementa essas entregas finais.

---

## Avaliação independente e resultados experimentais

### Como a prova é gerada e congelada

1. **Geração antes da resolução (`src/evaluation/generator.py`):** o agente gerador (`GeminiProposer`) recebe apenas o `IssueCase` congelado e ferramentas somente-leitura, inspeciona o repositório no `base_commit` e propõe critérios ponderados (pesos somando 100), testes privados (`PrivateTestBundle`) e o mapeamento de quais testes reproduzem o bug e quais preservam o comportamento existente.
2. **Validação no código original:** antes de qualquer arquitetura rodar, a prova é executada no código sem correção em um sandbox Docker isolado (`--network none`). A proposta só é aceita se:
   - todos os testes de reprodução falharem (`FAILED`, não erro de coleta) pelo motivo esperado;
   - todos os testes de preservação passarem (`PASSED`) no original;
   - o gerador não tiver alterado nenhum arquivo do workspace.
3. **Baseline pública estável:** a suíte pública do repositório roda duas vezes no original; apenas testes que passam nas duas execuções entram na baseline de regressão (descartando testes instáveis ou que dependem de internet externa).
4. **Congelamento com integridade (`src/evaluation/store.py`):** rubrica, testes privados e manifesto são salvos em `private_eval/<case_id>/` (fora do Git, diretório `700`, arquivos `400`) com hashes SHA-256 verificados a cada leitura.

### Gates obrigatórios, fórmula da nota e juiz cego

Cada patch candidato é reaplicado em um workspace Docker limpo e independente (`src/environments/adapter.py`), com os testes privados montados fora de `/workspace` em modo somente-leitura (`/private_tests:ro`).

- **Fórmula da nota (`0` a `100`):** $\text{nota} = \sum_i \text{peso}_i \times \text{score}_i$, onde cada critério de teste vale a fração de testes mapeados aprovados (`[0, 1]`) e cada critério qualitativo (`judge`) vale `0`, `0.5` ou `1`.
- **Gates obrigatórios (não compensáveis por nota alta):** o status só é `passed` se **todos** forem verdadeiros simultaneamente:
  1. `reproduction_passed`: todos os testes privados de reprodução passaram após o patch;
  2. `no_new_regressions`: todos os testes privados de preservação e a baseline pública continuam passando;
  3. `security_passed`: o diff não escapa do repositório, não altera testes existentes nem arquivos de harness (`conftest.py`, `pytest.ini`, `tox.ini`, `setup.cfg`, `noxfile.py`, `.github/`);
  4. nota `1.0` em todos os critérios marcados como obrigatórios (`mandatory=True`).
- **Juiz LLM cego (`GeminiJudge`):** só roda para critérios `verification="judge"` depois que o patch aplicou, sem receber o nome da arquitetura, limitado a peso máximo 30, sem poder de aprovar sozinho, e recebe `0` se não citar evidência concreta do diff/diagnóstico.
- **Contabilização honesta (`src/evaluation/metrics.py`):** falhas, timeouts e `budget_exceeded` entram no denominador da taxa de acerto; métricas ausentes ficam como `null` (nunca `0`); custos são calculados pela tabela de preços datada e separados por etapa (seleção, geração de rubricas, resolução por arquitetura e avaliação), além do total ponta a ponta.

### Resultados experimentais (`psf/requests#7661`, seed `42`, Docker `--network none`)

Execução realizada via `python -m src.experiment --out results/calibrated-200k --max-tokens 200000 --max-seconds 600` sobre o caso congelado `psf-requests-issue-7661` (`commit 6e83187b8feb273ed4c6cdab5efd8d54901dfab3`, Python `3.12`), com suíte pública hermética no Docker sem rede (594 testes estáveis passando offline; desmarcados apenas os 4 testes `TestTimeout` que tentam conectar em `10.255.255.1`) e orçamento comum calibrado para repositório real (`Budget(max_attempts=3, max_tool_calls=30, max_seconds=600, max_tokens=200000)`).

Modelo: `gemini-3.8-flash`. Preço: US$ 0.75 / 3.75 por milhão de tokens de entrada / saída, consultado em 2026-12-12 (https://ai.google.dev/gemini-api/docs/pricing).

| Arquitetura | Acerto | Aprovados/submetidos | Avaliação inválida | Orçamento estourado | Tokens entrada | Tokens saída | Latência (s) | Custo médio | Custo por acerto | Tentativas | Chamadas de ferramenta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| workflow | 100% | 1/1 | 0 | 0 | 16598.00 | 54159.00 | 482.93 | US$ 0.215545 | US$ 0.215545 | 1.00 | 10.00 |
| single_agent | 0% | 0/1 | 0 | 1 | 190661.00 | 15435.00 | 455.04 | US$ 0.200877 | — | 0.00 | 24.00 |
| multi_agent | 0% | 0/1 | 0 | 1 | 152712.00 | 93150.00 | 517.53 | US$ 0.463846 | — | 1.00 | 19.00 |

| Caso | workflow | single_agent | multi_agent |
|---|---|---|---|
| psf-requests-issue-7661 | passed (100) | failed (0) | failed (0) |

| Etapa | Chamadas ao modelo | Tokens entrada | Tokens saída | Latência (s) | Custo |
|---|---|---|---|---|---|
| seleção de issue | 10 | 13602 | 7378 | 493.63 | US$ 0.037869 |
| geração de rubricas | — | 104847 | 5571 | 223.82 | US$ 0.099527 |
| resolução: workflow | — | 16598 | 54159 | 482.93 | US$ 0.215545 |
| resolução: single_agent | — | 190661 | 15435 | 455.04 | US$ 0.200877 |
| resolução: multi_agent | — | 152712 | 93150 | 517.53 | US$ 0.463846 |
| avaliação | — | 1809 | 461 | 83.85 | US$ 0.003086 |
| total ponta a ponta | — | 480229 | 176154 | 2256.80 | US$ 1.020749 |

#### Análise dos resultados e escolha arquitetural

- **Pipeline ponta a ponta validado com 0 avaliações inválidas:** a seleção congelou `psf/requests#7661`, a geração de rubricas validou e congelou 4 critérios (reprodução de substring `"digest"`, campos `realm`/`nonce` ausentes, preservação de Digest válido e diagnóstico qualitativo via juiz cego) e a avaliação independente custou apenas **US$ 0,003086** (83,85 s incluindo todos os testes privados e os 594 testes públicos no Docker).
- **Arquitetura recomendada pelos resultados — `workflow` (nota `100/100`, US$ `0,216` por acerto):** o pipeline fixo em fases (estilo *Agentless*) resolveu a issue de primeira (`1` tentativa, `10` chamadas de ferramenta, `70.757` tokens totais) com um patch mínimo em `src/requests/auth.py` que passou em todos os testes privados, nos 594 testes públicos da baseline sem regressão, nos checks de segurança e recebeu nota `1.0` do juiz cego.
- **`single_agent` (0%, `budget_exceeded`, US$ `0,201`):** no loop exploratório livre, acumulou `190.661` tokens de entrada em `24` chamadas de ferramenta sem chegar a submeter uma edição (`attempts = 0`), ilustrando o custo de acúmulo de contexto sem fases estruturadas.
- **`multi_agent` (0%, `budget_exceeded`, US$ `0,464`):** o Investigador diagnosticou a causa raiz com confiança `1.00`, mas o overhead de coordenação entre múltiplos agentes (Supervisor, Investigador, Implementador e Testador) consumiu `245.862` tokens (`2,15×` o custo do `workflow`) e esgotou o orçamento ao tentar aplicar a edição em `src/requests/auth.py`.
- **Nota sobre a rodada diagnóstica inicial (`40.000` tokens):** com o orçamento padrão herdado da fixture pequena (`DEFAULT_BUDGET`, 40k tokens) e sem filtro hermético para os 4 testes dependentes de rede externa, todas as três arquiteturas terminaram em `budget_exceeded` (custo ponta a ponta US$ `0,586`). O contraste entre as duas rodadas motivou o filtro hermético de testes offline no sandbox e a calibração do orçamento para repositórios reais.

### Limitações conhecidas

- **Amostra atual de 1 caso real (`psf/requests#7661`):** suficiente para validar todo o pipeline em produção Docker e evidenciar trade-offs concretos entre as arquiteturas, mas recomenda-se expandir para mais issues elegíveis do catálogo para ganho de poder estatístico.
- **Formato `edit_file(path, content)` de arquivo inteiro:** obriga os agentes a reemitirem arquivos completos, elevando tokens de saída especialmente no `multi_agent` quando envolve arquivos extensos.
- **Mesmo modelo como resolvedor e juiz (`gemini-3.8-flash`):** há risco residual de auto-preferência, mitigado pela avaliação cega, peso máximo 30 e impossibilidade de aprovar sem passar nos gates objetivos de teste.
- **Orçamento de tempo (`max_seconds`):** comandos individuais têm timeout real no sandbox Docker, mas o teto total por arquitetura ainda é verificado ao fim da execução no orquestrador.

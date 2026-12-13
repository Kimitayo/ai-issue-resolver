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

Execução realizada via `python -m src.experiment --out results` sobre o caso congelado `psf-requests-issue-7661` (`commit 6e83187b8feb273ed4c6cdab5efd8d54901dfab3`, Python `3.12`), com orçamento comum `Budget(max_attempts=3, max_tool_calls=30, max_seconds=300, max_tokens=40000)`.

Modelo: `gemini-3.8-flash`. Preço: US$ 0.75 / 3.75 por milhão de tokens de entrada / saída, consultado em 2026-12-12 (https://ai.google.dev/gemini-api/docs/pricing).

| Arquitetura | Acerto | Aprovados/submetidos | Avaliação inválida | Orçamento estourado | Tokens entrada | Tokens saída | Latência (s) | Custo médio | Custo por acerto | Tentativas | Chamadas de ferramenta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| workflow | 0% | 0/1 | 0 | 1 | 30681.00 | 22993.00 | 289.29 | US$ 0.109234 | — | 1.00 | 14.00 |
| single_agent | 0% | 0/1 | 0 | 1 | 46464.00 | 724.00 | 144.93 | US$ 0.037563 | — | 0.00 | 5.00 |
| multi_agent | 0% | 0/1 | 0 | 1 | 59100.00 | 68747.00 | 370.41 | US$ 0.302126 | — | 0.00 | 13.00 |

| Caso | workflow | single_agent | multi_agent |
|---|---|---|---|
| psf-requests-issue-7661 | failed (0) | failed (0) | failed (0) |

| Etapa | Chamadas ao modelo | Tokens entrada | Tokens saída | Latência (s) | Custo |
|---|---|---|---|---|---|
| seleção de issue | 10 | 13602 | 7378 | 493.63 | US$ 0.037869 |
| geração de rubricas | — | 104847 | 5571 | 223.82 | US$ 0.099527 |
| resolução: workflow | — | 30681 | 22993 | 289.29 | US$ 0.109234 |
| resolução: single_agent | — | 46464 | 724 | 144.93 | US$ 0.037563 |
| resolução: multi_agent | — | 59100 | 68747 | 370.41 | US$ 0.302126 |
| avaliação | — | 0 | 0 | 0.00 | US$ 0.000000 |
| total ponta a ponta | — | 254694 | 105413 | 1522.08 | US$ 0.586319 |

#### Análise dos resultados

- **Pipeline ponta a ponta validado com 0 avaliações inválidas:** a seleção congelou `psf/requests#7661`, a geração de rubricas validou e congelou 4 critérios (reprodução do bug de substring `"digest"`, ausência de campos `realm`/`nonce`, preservação de Digest válido e diagnóstico qualitativo) sobre a baseline pública estável do `psf/requests` (594 testes estáveis offline no Docker), e as três arquiteturas rodaram de forma independente em containers Docker sem rede.
- **Gargalo de orçamento e formato de edição em repositório real:** todas as três arquiteturas estouraram o orçamento padrão de **40.000 tokens** definido na base inicial do projeto:
  - `single_agent` estourou apenas lendo arquivos grandes do repositório em 5 chamadas (`46.464` tokens de entrada).
  - `workflow` acertou o diagnóstico em 14 chamadas, mas estourou o teto somando entrada + saída (`53.674` tokens).
  - `multi_agent` acertou o diagnóstico (confiança `0.95`) e formulou a correção em `src/requests/auth.py`, mas como o contrato `edit_file(path, content)` exige enviar o arquivo inteiro, ao tentar editar também `tests/test_requests.py` (>100 KB) a saída estruturada truncou (`OutputParserException`) e consumiu `127.847` tokens (custo ~8× maior que `single_agent` e ~2,8× maior que `workflow`).

### Limitações conhecidas

- **Amostra atual de 1 caso real (`psf/requests#7661`):** suficiente para validar o pipeline completo e expor o gargalo de orçamento/edição, mas insuficiente para conclusões estatísticas entre arquiteturas sem ampliar o conjunto de issues e ajustar o teto de tokens ou adotar edição por trecho/diff.
- **Mesmo modelo como resolvedor e juiz (`gemini-3.8-flash`):** há risco residual de auto-preferência, mitigado pela avaliação cega, peso máximo 30 e impossibilidade de aprovar sem passar nos gates objetivos de teste.
- **Orçamento de tempo (`max_seconds`):** comandos individuais têm timeout real no sandbox Docker, mas o teto total por arquitetura ainda é verificado ao fim da execução no orquestrador.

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
  3. `security_passed`: o diff não escapa do repositório, não altera nem apaga testes existentes (acrescentar testes novos, inclusive em arquivo de teste existente, é permitido, como num PR real) nem arquivos de harness (`conftest.py`, `pytest.ini`, `tox.ini`, `setup.cfg`, `noxfile.py`, `.github/`);
  4. nota `1.0` em todos os critérios marcados como obrigatórios (`mandatory=True`).
- **Juiz LLM cego (`GeminiJudge`):** só roda para critérios `verification="judge"` depois que o patch aplicou, sem receber o nome da arquitetura, limitado a peso máximo 30, sem poder de aprovar sozinho, e recebe `0` se não citar evidência concreta do diff/diagnóstico.
- **Contabilização honesta (`src/evaluation/metrics.py`):** falhas, timeouts e `budget_exceeded` entram no denominador da taxa de acerto; métricas ausentes ficam como `null` (nunca `0`); custos são calculados pela tabela de preços datada e separados por etapa (seleção, geração de rubricas, resolução por arquitetura e avaliação), além do total ponta a ponta.

### Resultados experimentais (3 issues reais de `psf/requests`, Docker `--network none`)

Casos, todos no mesmo commit congelado (`v2.34.2`, `6e83187b8feb273ed4c6cdab5efd8d54901dfab3`), escolhidos para cobrir módulos e tipos de bug diferentes:

| Caso | Bug | Módulo provável | Como entrou |
|---|---|---|---|
| `#7661` | `HTTPDigestAuth` trata cabeçalho com a palavra "digest" como desafio Digest e quebra com `KeyError` | `auth.py` (12 mil caracteres) | sorteado pela seleção (seed `42`) |
| `#7652` | regressão da 2.34: `files=` com `NamedTemporaryFile` gera `TypeError` no multipart | `models.py` (42 mil) | escolhido manualmente entre as 7 elegíveis da mesma seleção |
| `#7659` | `Content-Length` conta elementos, não bytes, em `memoryview` tipada | `utils.py` (36 mil) | escolhido manualmente entre as 7 elegíveis da mesma seleção |

Orçamento comum por execução: `Budget(max_attempts=3, max_tool_calls=30, max_seconds=600, max_tokens=200000)`. As três arquiteturas e o gerador usam o mesmo limite de leitura (`MAX_FILE_CHARS = 50.000`, `MAX_OBSERVATION_CHARS = 6.000` em `src/common/config.py`). Comando: `python -m src.experiment --out results/three-cases --case fixtures/cases/psf-requests-issue-7652.json --case fixtures/cases/psf-requests-issue-7659.json`, com um processo por caso em paralelo (`--only`) e reavaliação final por `python -m src.experiment.reevaluate` (ver ressalvas).

Modelo: `gemini-3.8-flash`. Preço: US$ 0.75 / 3.75 por milhão de tokens de entrada / saída, consultado em 2026-12-12 (https://ai.google.dev/gemini-api/docs/pricing).

| Arquitetura | Acerto | Aprovados/submetidos | Avaliação inválida | Orçamento estourado | Tokens entrada | Tokens saída | Latência (s) | Custo médio | Custo por acerto | Tentativas | Chamadas de ferramenta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| workflow | 67% | 2/3 | 0 | 0 | 33461.67 | 17987.33 | 234.30 | US$ 0.092549 | US$ 0.138823 | 0.67 | 10.33 |
| single_agent | 0% | 0/3 | 0 | 3 | 212139.00 | 5830.33 | 169.33 | US$ 0.180968 | — | 0.00 | 12.00 |
| multi_agent | 33% | 1/3 | 0 | 2 | 137587.00 | 77205.33 | 444.07 | US$ 0.392710 | US$ 1.178131 | 1.33 | 20.00 |

| Caso | workflow | single_agent | multi_agent |
|---|---|---|---|
| psf-requests-issue-7652 | passed (100) | failed (0) | failed (0) |
| psf-requests-issue-7659 | passed (100) | failed (0) | passed (100) |
| psf-requests-issue-7661 | failed (0) | failed (0) | failed (0) |

| Etapa | Chamadas ao modelo | Tokens entrada | Tokens saída | Latência (s) | Custo |
|---|---|---|---|---|---|
| seleção de issue | 10 | 13602 | 7378 | 493.63 | US$ 0.037869 |
| geração de rubricas | — | 902748 | 25528 | 741.60 | US$ 0.772791 |
| resolução: workflow | — | 100385 | 53962 | 702.91 | US$ 0.277646 |
| resolução: single_agent | — | 636417 | 17491 | 507.98 | US$ 0.542904 |
| resolução: multi_agent | — | 412761 | 231616 | 1332.22 | US$ 1.178131 |
| avaliação | — | 7963 | 1501 | 257.08 | US$ 0.011601 |
| total ponta a ponta | — | 2073876 | 337476 | 4035.40 | US$ 2.820942 |

A linha "avaliação" é a da reavaliação final; a linha "geração de rubricas" soma os três casos (a de `#7661` foi gerada na rodada anterior e reaproveitada, mesma prova).

#### Análise dos resultados e escolha arquitetural

- **`workflow` é a arquitetura sustentada pelos resultados:** resolveu 2 de 3 casos com o menor custo (US$ 0,09 por caso, US$ 0,14 por acerto) e o menor consumo de tokens, sem estourar orçamento. O fluxo fixo em fases (estilo *Agentless*) lê o que precisa, propõe um patch e testa, sem acumular contexto.
- **`multi_agent`** resolveu 1 de 3 (`#7659`) a US$ 0,39 por caso (US$ 1,18 por acerto, 8,5× o workflow). Nos outros dois, o Investigador achou a causa, mas a coordenação entre Supervisor, Investigador, Implementador e Testador e a reescrita de arquivos inteiros esgotaram os 200 mil tokens.
- **`single_agent`** estourou o orçamento nos 3 casos com só ~12 chamadas de ferramenta: o histórico inteiro é reenviado a cada passo e cada leitura de arquivo grande soma ~12 mil tokens, até ~212 mil de entrada sem submeter patch.
- **Variação entre execuções:** o `workflow` resolveu `#7661` numa rodada anterior e, nesta, terminou sem propor edição. Com o modelo não determinístico, 3 casos dão evidência consistente, não prova estatística.
- **Avaliação barata e sem falhas próprias:** 0 avaliações inválidas; o avaliador custa ~US$ 0,001 por execução. O gerador é a etapa mais cara depois da resolução (US$ 0,77 nos 3 casos) porque relê arquivos grandes a cada passo; duas propostas foram rejeitadas corretamente (um teste de preservação que falhava no original e um teste que falhava por outro motivo) e refeitas na 2ª tentativa.

#### Histórico das rodadas (o que mudou e por quê)

1. **40 mil tokens / 300 s, só `#7661`:** as três estouraram o orçamento antes de qualquer patch (US$ 0,59). Motivou a calibração do orçamento para repositório real e o filtro dos 4 testes de `TestTimeout` que tentam rede externa.
2. **200 mil tokens / 600 s, só `#7661`:** `workflow` 1/1, as outras 0/1. Revelou que os limites de leitura eram diferentes entre arquiteturas (24 mil no workflow e no agente único, 8 mil no multiagente), contrariando "mesmas ferramentas".
3. **Rodada atual, 3 casos:** limites igualados antes de rodar. Depois da rodada, a regra de segurança foi corrigida (ver ressalvas) e as 9 execuções foram reavaliadas com a mesma regra.

### Limitações e ressalvas

- **Amostra pequena (3 casos de um mesmo repositório, 1 execução por arquitetura):** suficiente para mostrar um padrão consistente de acerto e custo, não para afirmar diferença estatisticamente significativa. Dois casos foram escolhidos manualmente para variar módulo e tipo de bug, não sorteados.
- **Regra de segurança ajustada depois da rodada:** a regra original reprovava qualquer mudança em arquivo de teste existente e barrou o `multi_agent` em `#7659`, que só acrescentou um teste a `tests/test_utils.py`. A regra foi corrigida para proibir apenas alterar ou apagar testes existentes, e as 9 execuções foram reavaliadas com ela (`src/experiment/reevaluate.py`), sem rodar as arquiteturas de novo. Com a regra antiga, o `multi_agent` teria 0/3.
- **Latência medida com os 3 casos rodando em paralelo:** dentro de cada caso as arquiteturas rodam em sequência, mas a máquina e a API estavam compartilhadas entre os casos.
- **Formato `edit_file(path, content)` de arquivo inteiro:** obriga a reemitir arquivos de até 42 mil caracteres; uma edição por trecho (`old_text` → `new_text`, padrão *str_replace* do SWE-agent) reduziria tokens de saída.
- **Mesmo modelo como resolvedor e juiz (`gemini-3.8-flash`):** risco residual de auto-preferência, mitigado pela avaliação cega, peso máximo 30 e impossibilidade de aprovar sem os gates objetivos de teste.
- **Ajustes específicos de `psf/requests`:** dependências na imagem Docker e o filtro dos testes de rede valem para este repositório; outra biblioteca exige imagem e filtro próprios.
- **Orçamento de tempo (`max_seconds`):** comandos individuais têm timeout real no sandbox, mas o teto total por arquitetura é verificado ao fim da execução.

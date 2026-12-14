# AI Issue Resolver

**Sistema de IA Agêntica para identificação, investigação e resolução automatizada de bugs em projetos Python.**

[![Python](https://img.shields.io/badge/Python-3.12-blue)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-1C8C76)](https://www.langchain.com/langgraph)
[![Streamlit](https://img.shields.io/badge/Interface-Streamlit-FF4B4B)](https://streamlit.io/)
[![Docker](https://img.shields.io/badge/Execution-Docker-2496ED)](https://www.docker.com/)

**Aplicação:** https://issues.diegoponte.dev/

**Componentes:**
- Clara Virgínia Nascimento Santos
- Diego Medeiros Ponte
- Heloísa Maria Alves Severo
- Kalvin Felix Alves Maia
- Kauã Vinícius Ramos Campos

---

## Sumário

1. [Sobre o projeto](#1-sobre-o-projeto)
2. [Problema e objetivos](#2-problema-e-objetivos)
3. [Funcionalidades](#3-funcionalidades)
4. [Fluxo de funcionamento](#4-fluxo-de-funcionamento)
5. [Fontes de dados](#5-fontes-de-dados)
6. [Arquitetura do sistema](#6-arquitetura-do-sistema)
7. [Arquiteturas comparadas](#7-arquiteturas-comparadas)
8. [Ferramentas e ambiente de execução](#8-ferramentas-e-ambiente-de-execução)
9. [Avaliação independente](#9-avaliação-independente)
10. [Segurança](#10-segurança)
11. [Metodologia experimental](#11-metodologia-experimental)
12. [Resultados experimentais](#12-resultados-experimentais)
13. [Casos de falha e análise crítica](#13-casos-de-falha-e-análise-crítica)
14. [Tecnologias utilizadas](#14-tecnologias-utilizadas)
15. [Estrutura do projeto](#15-estrutura-do-projeto)
16. [Instalação e configuração](#16-instalação-e-configuração)
17. [Execução](#17-execução)
18. [Deploy e utilização](#18-deploy-e-utilização)
19. [Limitações e trabalhos futuros](#19-limitações-e-trabalhos-futuros)

---

## 1. Sobre o projeto

O **AI Issue Resolver** é uma plataforma experimental de IA Agêntica desenvolvida para investigar e resolver automaticamente problemas de software registrados como issues no GitHub.

A aplicação utiliza modelos de linguagem (LLMs), ferramentas de manipulação de código e ambientes isolados para realizar atividades que normalmente seriam executadas por um desenvolvedor durante a investigação e correção de bugs.

Seu principal diferencial é a implementação e comparação de três arquiteturas de IA Agêntica:

- **Workflow:** execução organizada em etapas predefinidas.
- **Single Agent:** um único agente que decide dinamicamente quais ações executar.
- **Multi-Agent:** múltiplos agentes especializados coordenados por um Supervisor.

As três arquiteturas recebem os mesmos problemas, ferramentas e limites computacionais, permitindo avaliar suas diferenças em capacidade de resolução, consumo de tokens, latência e custo.

A aplicação também possui um mecanismo de avaliação independente, responsável por verificar se as correções realmente resolvem os problemas sem introduzir novas falhas.

**Usuários-alvo:** desenvolvedores e mantenedores de bibliotecas Python que precisam investigar problemas registrados em repositórios de software.

## 2. Problema e objetivos

### Problema

A resolução de bugs em projetos de software envolve diversas atividades:

1. Compreender o problema descrito na issue.
2. Investigar o código-fonte relacionado.
3. Identificar a causa do comportamento incorreto.
4. Elaborar uma estratégia de correção.
5. Modificar os arquivos necessários.
6. Executar testes.
7. Verificar se a correção não introduziu regressões.

Esse processo exige conhecimento técnico, tempo de investigação e validação cuidadosa.

O AI Issue Resolver investiga como sistemas agênticos podem automatizar essas atividades, utilizando diferentes estratégias de organização e tomada de decisão.

### Objetivo geral

Desenvolver um sistema de IA Agêntica capaz de investigar e propor correções para bugs reais em bibliotecas Python, comparando diferentes arquiteturas e avaliando seus resultados de maneira independente.

### Objetivos específicos

- Integrar a aplicação à API do GitHub.
- Identificar e classificar issues elegíveis.
- Congelar os casos experimentais em versões específicas dos repositórios.
- Implementar três arquiteturas de resolução.
- Disponibilizar ferramentas para leitura, pesquisa, edição e execução de testes.
- Executar as arquiteturas em ambientes independentes.
- Gerar automaticamente critérios e testes privados.
- Implementar mecanismos de segurança.
- Comparar desempenho, consumo de recursos e custos.
- Disponibilizar uma interface para execução e visualização dos experimentos.

### Pergunta de pesquisa

**Qual arquitetura de IA Agêntica apresenta o melhor equilíbrio entre capacidade de resolução, consumo de recursos e custo computacional?**

## 3. Funcionalidades

- Configuração de diferentes provedores e modelos de linguagem.
- Seleção de bibliotecas Python cadastradas.
- Consulta automática de issues abertas no GitHub.
- Classificação semântica dos problemas.
- Seleção manual ou determinística de issues elegíveis.
- Congelamento do estado inicial dos casos experimentais.
- Execução das três arquiteturas.
- Manipulação controlada do código-fonte.
- Execução de testes automatizados.
- Avaliação independente das correções.
- Geração de métricas e relatórios comparativos.
- Download dos relatórios em Markdown.

## 4. Fluxo de funcionamento

O sistema foi organizado em etapas para separar a descoberta dos problemas, a preparação experimental, a resolução e a avaliação.

```mermaid
flowchart TD
    A["Usuário"] --> B["Interface Streamlit"]
    B --> C["Configuração do modelo"]
    C --> D["Seleção da biblioteca"]
    D --> E["GitHub API"]
    E --> F["Descoberta e classificação das issues"]
    F --> G["Seleção humana"]
    G --> H["Snapshot + Commit SHA"]

    H --> I["Geração de rubricas e testes privados"]
    I --> J["Validação e congelamento da avaliação"]

    J --> W["Workflow"]
    J --> S["Single Agent"]
    J --> M["Multi-Agent"]

    W --> V["Avaliador independente"]
    S --> V
    M --> V

    V --> R["Métricas e relatório"]
    R --> O["Resultados na interface"]
```

### Etapas do processo

**1. Configuração**

O usuário seleciona o provedor, o modelo de linguagem e fornece a credencial necessária.

**2. Descoberta das issues**

A aplicação consulta o GitHub e recupera as issues abertas do repositório selecionado.

**3. Classificação e elegibilidade**

As issues passam por filtros estruturais e classificação semântica para identificar bugs e regressões de baixa complexidade.

**4. Seleção humana**

O usuário escolhe quais problemas participarão do experimento.

**5. Congelamento do caso**

O sistema registra a descrição original, o repositório, a versão afetada, o commit SHA e a seed utilizada.

**6. Preparação da avaliação**

Um agente avaliador gera critérios e testes privados antes da execução das arquiteturas.

**7. Resolução**

As três arquiteturas recebem o mesmo problema e executam suas respectivas estratégias em ambientes independentes.

**8. Avaliação**

Os patches são reaplicados em ambientes limpos e submetidos aos testes privados e públicos.

**9. Consolidação**

As métricas são organizadas em um relatório comparativo.

## 5. Fontes de dados

O projeto utiliza informações provenientes de repositórios públicos e serviços externos.

| Fonte | Informações utilizadas |
|---|---|
| GitHub API | Issues abertas, títulos, descrições e informações dos repositórios. |
| Código-fonte do GitHub | Arquivos Python e estrutura dos projetos. |
| Commits e versões | Identificação do estado inicial do código. |
| Pytest | Testes públicos e verificação de regressões. |
| Gerador de avaliação | Rubricas e testes privados produzidos automaticamente. |
| Provedores de LLM | Classificação, investigação, implementação e avaliação qualitativa. |

### Política de seleção

As issues são selecionadas conforme critérios definidos pelo projeto:

- Devem estar abertas.
- Devem representar bugs ou regressões.
- Devem apresentar baixa complexidade.
- Precisam possuir comportamento esperado identificável.
- Devem apresentar informações suficientes para reprodução.
- O escopo deve ser localizado no código.
- Devem ser compatíveis com Linux, Docker e Pytest.
- Não podem depender de serviços externos, hardware específico, segredos ou rede durante os testes.
- Precisam possuir evidência de uma versão afetada identificável.

O sistema utiliza classificação semântica com LLM e regras determinísticas de elegibilidade.

Atualmente, o catálogo de bibliotecas está configurado com `psf/requests`.

## 6. Arquitetura do sistema

A aplicação foi organizada em módulos independentes, com responsabilidades específicas.

| Módulo | Responsabilidade |
|---|---|
| `app` | Interface de utilização com Streamlit. |
| `selection` | Descoberta, classificação e seleção das issues. |
| `common` | Contratos, schemas, configurações e integração com LLMs. |
| `architectures` | Implementação das três arquiteturas. |
| `tools` | Ferramentas de interação com os repositórios. |
| `environments` | Gerenciamento dos ambientes de execução. |
| `security` | Políticas de segurança e validação de operações. |
| `evaluation` | Geração de rubricas, testes e avaliação independente. |
| `experiment` | Orquestração dos experimentos e consolidação dos resultados. |

### Contratos compartilhados

O projeto utiliza Pydantic e Protocols para padronizar a comunicação entre os módulos.

O contrato principal de resolução é:

```python
class Resolver(Protocol):
    def resolve(
        self,
        case: IssueCase,
        tools: WorkspaceTools,
        budget: Budget
    ) -> ResolutionResult:
        ...
```

Assim, todas as arquiteturas recebem a mesma estrutura de entrada e devolvem resultados padronizados.

Isso permite comparar suas execuções sem alterar os mecanismos de avaliação.

## 7. Arquiteturas comparadas

### 7.1 Workflow

O Workflow utiliza um fluxo de execução estruturado, com etapas predefinidas e transições controladas.

**Etapas:**

1. Inventory: identifica os arquivos e executa os testes iniciais.
2. Plan: elabora um plano de investigação.
3. Investigate: pesquisa o código e lê os arquivos relevantes.
4. Propose: identifica a causa e propõe alterações.
5. Apply: aplica a correção.
6. Verify: executa os testes públicos.
7. Finalize: encerra a execução quando a verificação é concluída.

Caso a edição ou os testes falhem, o fluxo pode retornar à investigação, respeitando o limite de tentativas.

### 7.2 Single Agent

Utiliza um único agente que decide dinamicamente qual ferramenta executar.

O agente trabalha em um ciclo de decisão, ação e observação.

As ações disponíveis incluem:

- Listar arquivos.
- Pesquisar código.
- Ler arquivos.
- Editar arquivos.
- Executar testes.
- Consultar alterações.
- Finalizar ou desistir.

Diferentemente do Workflow, a sequência de operações não é totalmente definida previamente.

O modelo utiliza os resultados das ferramentas para decidir seus próximos passos.

### 7.3 Multi-Agent

Divide a resolução do problema entre agentes especializados, coordenados por um Supervisor.

| Agente | Responsabilidade |
|---|---|
| Supervisor | Analisa o estado e coordena a execução. |
| Investigator | Investiga o problema e identifica sua causa. |
| Implementer | Planeja e implementa a correção. |
| Tester | Executa os testes públicos e verifica a implementação. |

**Fluxo de coordenação:**

```mermaid
flowchart TD
    A["Supervisor"] --> B["Investigator"]
    A --> C["Implementer"]
    B --> A
    C --> D["Tester"]
    D --> A
    A --> E["Finalização"]
```

O sistema utiliza um estado compartilhado para registrar diagnósticos, evidências, alterações e resultados dos testes.

Também possui suporte à comunicação A2A para utilização de um Investigator remoto por HTTP e JSON-RPC.

## 8. Ferramentas e ambiente de execução

As três arquiteturas utilizam o mesmo conjunto de ferramentas.

| Ferramenta | Função |
|---|---|
| `list_files` | Lista os arquivos do repositório. |
| `read_file` | Lê o conteúdo de arquivos. |
| `search_code` | Pesquisa trechos no código. |
| `edit_file` | Cria ou atualiza arquivos permitidos. |
| `run_tests` | Executa testes com Pytest. |
| `git_diff` | Recupera as alterações realizadas. |

### Ambientes isolados

O projeto utiliza Docker para criar ambientes independentes de execução.

Cada arquitetura recebe uma cópia limpa do repositório, utilizando o mesmo commit SHA.

Isso impede que as alterações de uma arquitetura interfiram nos resultados das demais.

Os ambientes possuem limites de recursos e restrições de execução, incluindo:

- Memória: 512 MB.
- CPU: 1 núcleo.
- Processos: limite de 128.
- Rede desabilitada durante a resolução.
- Remoção de privilégios adicionais.

Os testes privados são disponibilizados somente ao ambiente de avaliação.

## 9. Avaliação independente

Um dos principais diferenciais do projeto é o mecanismo de avaliação independente.

O sistema não considera uma solução correta apenas porque o agente informou que resolveu o problema ou porque os testes públicos passaram.

Cada patch é submetido a uma avaliação baseada em critérios e testes privados, preparados antes da execução das arquiteturas.

### 9.1 Geração das rubricas

Um agente avaliador analisa a issue e o código original.

A partir dessas informações, gera:

- Critérios de avaliação.
- Pesos para cada critério.
- Testes privados.
- Mapeamento entre critérios e testes.
- Testes de reprodução do problema.
- Testes de preservação do comportamento existente.

Os pesos devem somar 100.

### 9.2 Validação e congelamento

Antes da execução das arquiteturas, os testes são executados no código original.

A proposta somente é aceita quando:

- Os testes de reprodução falham pelo motivo esperado.
- Os testes de preservação passam.
- O gerador não modifica o workspace.

A suíte pública também é executada duas vezes no código original. Apenas os testes aprovados nas duas execuções entram na baseline de regressão.

As rubricas e os testes privados são armazenados fora do Git e protegidos por hashes SHA-256.

### 9.3 Avaliação das correções

Cada patch é reaplicado em um ambiente limpo e independente.

O avaliador verifica três condições principais:

1. **Correção do bug:** os testes que reproduziam o problema precisam passar.
2. **Ausência de regressões:** os testes de preservação e a baseline pública precisam continuar passando.
3. **Segurança:** o patch não pode escapar do repositório, alterar ou apagar testes existentes nem modificar arquivos protegidos do ambiente de avaliação.

Além disso, todos os critérios marcados como obrigatórios precisam receber pontuação máxima.

### 9.4 Cálculo da nota

A pontuação utiliza uma soma ponderada:

\[
Nota = \sum_{i=1}^{n} Peso_i \times Score_i
\]

Onde:

- **Peso:** importância do critério, com soma total igual a 100.
- **Score:** pontuação do critério, variando de 0 a 1.
- **Somatório:** soma dos resultados de todos os critérios.

Critérios verificados por testes recebem a proporção de testes aprovados.

Critérios qualitativos podem ser avaliados por um juiz LLM, que atribui 0, 0,5 ou 1 e precisa apresentar evidências.

O juiz não conhece a arquitetura responsável pelo patch, possui peso máximo total de 30 e não pode aprovar uma solução sozinho.

**Importante:** uma nota elevada não garante aprovação. Todos os gates obrigatórios também precisam ser atendidos.

O sistema diferencia falhas de resolução (`failed`) de problemas no próprio processo de avaliação (`invalid_evaluation`).

## 10. Segurança

Como os agentes trabalham com código externo e executam operações em repositórios, o projeto implementa diferentes mecanismos de proteção.

| Mecanismo | Aplicação |
|---|---|
| Proteção contra prompt injection | Conteúdos das issues e dos repositórios são tratados como dados não confiáveis. |
| Controle de arquivos | O agente só acessa caminhos permitidos dentro do workspace. |
| Comandos autorizados | Apenas executáveis presentes em uma lista permitida podem ser utilizados. |
| Proteção de credenciais | Variáveis sensíveis são removidas do ambiente de execução. |
| Ocultação de segredos | Possíveis chaves e tokens são mascarados nas saídas. |
| Isolamento Docker | Código executado em containers sem acesso à rede. |
| Proteção dos testes | Testes privados ficam fora da área editável dos agentes. |
| Controle de alterações | O avaliador bloqueia modificações indevidas em testes e arquivos protegidos. |

### Proteções adicionais

O ambiente Docker utiliza:

- `--network none`
- `--cap-drop ALL`
- `--security-opt no-new-privileges`
- Limites de memória, CPU e processos.

O sistema também valida caminhos, bloqueia operadores de shell não permitidos, aplica timeout aos comandos e limita o tamanho das saídas.

A interface não publica automaticamente patches ou Pull Requests no GitHub.

**Human-in-the-Loop:** o usuário participa da seleção das issues e confirma o início da execução, incluindo a ciência dos possíveis custos de API.

## 11. Metodologia experimental

Os experimentos foram realizados utilizando o repositório público `psf/requests`, uma biblioteca Python para comunicação HTTP.

### Casos selecionados

| Issue | Problema | Arquivo relacionado |
|---|---|---|
| [#7661](https://github.com/psf/requests/issues/7661) | Erro `KeyError` no tratamento de autenticação Digest. | `auth.py` |
| [#7652](https://github.com/psf/requests/issues/7652) | `TypeError` ao utilizar `NamedTemporaryFile` com `files=`. | `models.py` |
| [#7659](https://github.com/psf/requests/issues/7659) | Cálculo incorreto de `Content-Length` para `memoryview` tipada. | `utils.py` |

### Controle experimental

Os três casos do benchmark principal utilizam:

| Parâmetro | Configuração |
|---|---|
| Repositório | `psf/requests` |
| Versão inicial | `v2.34.2` |
| Python | 3.12 |
| Commit SHA | `6e83187b8feb273ed4c6cdab5efd8d54901dfab3` |
| Modelo | `gemini-3.8-flash` |
| Tentativas máximas | 3 |
| Chamadas de ferramentas | 30 |
| Tempo máximo | 600 segundos |
| Tokens máximos | 200.000 |

Todas as arquiteturas utilizam as mesmas ferramentas e os mesmos limites computacionais.

Cada execução recebe um workspace independente.

### Métricas avaliadas

- Taxa de acerto.
- Quantidade de tokens de entrada.
- Quantidade de tokens de saída.
- Latência.
- Custo médio.
- Custo por correção aprovada.
- Quantidade de tentativas.
- Chamadas de ferramentas.
- Execuções que excederam o orçamento.

Falhas e timeouts são contabilizados como falhas na taxa de acerto. Avaliações inválidas são apresentadas separadamente.

## 12. Resultados experimentais

### 12.1 Benchmark principal — três issues

Os resultados consolidados do benchmark principal foram:

| Métrica | Workflow | Single Agent | Multi-Agent |
|---|---:|---:|---:|
| Taxa de acerto | **67%** | 0% | 33% |
| Aprovados | 2/3 | 0/3 | 1/3 |
| Avaliações inválidas | 0 | 0 | 0 |
| Orçamentos excedidos | 0 | 3 | 2 |
| Tokens de entrada (média) | 33.461,67 | 212.139 | 137.587 |
| Tokens de saída (média) | 17.987,33 | 5.830,33 | 77.205,33 |
| Latência média | 234,30 s | 169,33 s | 444,07 s |
| Custo médio | US$ 0,092549 | US$ 0,180968 | US$ 0,392710 |
| Custo por acerto | US$ 0,138823 | — | US$ 1,178131 |

### Resultados por caso

| Caso | Workflow | Single Agent | Multi-Agent |
|---|---|---|---|
| #7652 | Aprovado (100) | Reprovado (0) | Reprovado (0) |
| #7659 | Aprovado (100) | Reprovado (0) | Aprovado (100) |
| #7661 | Reprovado (0) | Reprovado (0) | Reprovado (0) |

### 12.2 Execução complementar — issue #7659

Além do benchmark de três issues, foi realizada uma execução individual adicional pela interface Streamlit.

Essa execução deve ser interpretada separadamente do benchmark principal.

| Métrica | Workflow | Single Agent | Multi-Agent |
|---|---:|---:|---:|
| Taxa de acerto | **100%** | 0% | 0% |
| Aprovados | 1/1 | 0/1 | 0/1 |
| Tokens de entrada | 38.990 | 198.781 | 58.819 |
| Tokens de saída | 32.270 | 7.721 | 5.991 |
| Latência | 323,58 s | 69,67 s | 765,31 s |
| Custo | US$ 0,150255 | US$ 0,178039 | US$ 0,066581 |
| Orçamento excedido | 0 | 1 | 1 |
| Chamadas de ferramentas | 10 | 10 | 25 |

**Interpretação dessa execução:**

- Workflow foi a única arquitetura aprovada.
- Single Agent apresentou a menor latência, mas ultrapassou o orçamento de tokens.
- Multi-Agent apresentou o menor custo financeiro, porém ultrapassou o limite de tempo.

### Custos por etapa — execução individual

| Etapa | Tokens de entrada | Tokens de saída | Custo |
|---|---:|---:|---:|
| Seleção da issue | 7.287 | 2.215 | US$ 0,013772 |
| Geração das rubricas | 451.785 | 13.382 | US$ 0,389021 |
| Resolução: Workflow | 38.990 | 32.270 | US$ 0,150255 |
| Resolução: Single Agent | 198.781 | 7.721 | US$ 0,178039 |
| Resolução: Multi-Agent | 58.819 | 5.991 | US$ 0,066581 |
| Avaliação | 1.944 | 362 | US$ 0,002815 |
| **Total ponta a ponta** | **757.606** | **61.941** | **US$ 0,800483** |

Os custos foram calculados utilizando os preços registrados para o Gemini 3.8 Flash: US$ 0,75 por milhão de tokens de entrada e US$ 3,75 por milhão de tokens de saída, consultados em 12/12/2026.

Referência: [Google Gemini API Pricing](https://ai.google.dev/gemini-api/docs/pricing).

### 12.3 Análise comparativa

**Workflow**

Apresentou o melhor desempenho geral no benchmark principal, resolvendo dois dos três problemas.

Também apresentou o menor custo médio e consumo de tokens, sem exceder o orçamento nas três execuções.

**Single Agent**

Não conseguiu aprovar nenhum caso no benchmark principal.

O histórico de observações e o envio recorrente de contexto ao modelo contribuíram para o elevado consumo de tokens.

**Multi-Agent**

Conseguiu resolver um dos três problemas, mas apresentou custos e latência superiores no benchmark principal.

A coordenação entre especialistas aumenta o volume de interações e informações compartilhadas.

### Decisão arquitetural

Com base no benchmark principal, o Workflow foi escolhido como a arquitetura mais sustentada pelos resultados para a resolução dos problemas avaliados.

A interface publicada mantém a possibilidade de executar as três arquiteturas para fins de comparação e experimentação.

## 13. Casos de falha e análise crítica

Os resultados também evidenciaram limitações importantes.

### Falhas observadas

**Single Agent**
- Excedeu o orçamento nos três casos do benchmark principal.
- Apresentou consumo elevado de tokens de entrada.
- Não conseguiu submeter patches aprovados.

**Multi-Agent**
- Excedeu o orçamento em dois dos três casos.
- Apresentou maior latência média.
- O custo de coordenação entre especialistas impactou a eficiência.

**Workflow**
- Não conseguiu aprovar a issue #7661 na rodada principal, embora tenha resolvido esse mesmo caso em uma execução anterior.
- Demonstra que os resultados podem variar entre execuções do modelo.

### Ajuste na avaliação de segurança

Durante o desenvolvimento, uma regra inicial reprovava qualquer alteração em arquivos de teste existentes.

A regra foi ajustada para permitir a inclusão de novos testes, mas continuar proibindo a alteração ou exclusão dos testes originais.

As nove execuções do benchmark principal foram reavaliadas com a regra corrigida, sem executar novamente as arquiteturas.

Os resultados apresentados refletem essa avaliação revisada.

### Limitações experimentais

- Apenas três issues no benchmark principal.
- Todos os casos pertencem ao mesmo repositório.
- Duas issues foram escolhidas manualmente entre as candidatas elegíveis.
- Foi realizada uma execução por arquitetura em cada caso.
- Modelos de linguagem podem produzir resultados diferentes entre execuções.
- O mesmo modelo foi utilizado na resolução e na avaliação qualitativa, embora o juiz não conheça a arquitetura responsável.
- O formato de edição de arquivos completos pode aumentar o consumo de tokens.
- O catálogo de bibliotecas ainda possui apenas `requests` cadastrada.

Portanto, os resultados demonstram tendências para o cenário avaliado, mas não constituem uma prova estatística de superioridade universal de uma arquitetura.

## 14. Tecnologias utilizadas

| Tecnologia | Aplicação |
|---|---|
| Python 3.12 | Linguagem principal. |
| LangGraph | Construção e orquestração dos fluxos agênticos. |
| LangChain | Integração com modelos de linguagem. |
| Google Gemini | Modelo utilizado nos experimentos. |
| Pydantic | Validação de dados e saídas estruturadas. |
| Streamlit | Interface da aplicação. |
| Docker | Isolamento dos ambientes de execução. |
| Pytest | Testes automatizados. |
| GitHub API | Descoberta de issues e consulta aos repositórios. |
| A2A SDK | Comunicação entre agentes remotos. |
| Uvicorn | Servidor ASGI para componentes HTTP. |
| Python-dotenv | Gerenciamento de variáveis de ambiente. |

### Provedores de LLM suportados

O projeto possui integração com:

- Google Gemini.
- OpenAI.
- Anthropic.
- OpenRouter.
- Provedores compatíveis com a API OpenAI.
- Ollama (modelos locais).

## 15. Estrutura do projeto

```text
ai-issue-resolver/
│
├── app/
│   └── main.py
│
├── docker/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── entrypoint.sh
│   └── README.md
│
├── docs/
│   └── integration.md
│
├── fixtures/
│   ├── cases/
│   ├── library/
│   ├── selections/
│   └── issue.json
│
├── mocks/
│   └── tools.py
│
├── src/
│   ├── architectures/
│   │   ├── workflow/
│   │   ├── single_agent/
│   │   └── multi_agent/
│   │       ├── agents/
│   │       ├── a2a/
│   │       ├── supervisor.py
│   │       ├── graph.py
│   │       ├── executor.py
│   │       ├── resolver.py
│   │       └── state.py
│   │
│   ├── common/
│   │   ├── config.py
│   │   ├── contracts.py
│   │   ├── llm.py
│   │   └── schemas.py
│   │
│   ├── environments/
│   │   ├── adapter.py
│   │   ├── backends.py
│   │   ├── manager.py
│   │   └── models.py
│   │
│   ├── evaluation/
│   │   ├── agents.py
│   │   ├── evaluator.py
│   │   ├── generator.py
│   │   ├── metrics.py
│   │   ├── report.py
│   │   ├── scoring.py
│   │   └── store.py
│   │
│   ├── experiment/
│   │   ├── __main__.py
│   │   ├── runner.py
│   │   └── reevaluate.py
│   │
│   ├── security/
│   │   ├── guard.py
│   │   └── policy.py
│   │
│   ├── selection/
│   │   ├── catalog.py
│   │   ├── classifier.py
│   │   ├── github_client.py
│   │   ├── policy.py
│   │   ├── selector.py
│   │   └── snapshot.py
│   │
│   └── tools/
│       └── workspace_tools.py
│
├── tests/
│   ├── app/
│   ├── evaluation/
│   ├── experiment/
│   ├── selection/
│   └── test_*.py
│
├── .env-example
├── .gitignore
├── Dockerfile
├── requirements.txt
└── README.md
```

## 16. Instalação e configuração

### Pré-requisitos

- Python 3.12.
- Git.
- Docker Desktop ou Docker Engine.
- Chave de API de um provedor de LLM, exceto para utilização de modelos locais pelo Ollama.

### 16.1 Clonar o repositório

```bash
git clone https://github.com/Kimitayo/ai-issue-resolver.git

cd ai-issue-resolver
```

### 16.2 Criar ambiente virtual

**Windows PowerShell:**

```powershell
py -3.12 -m venv .venv

.venv\Scripts\Activate.ps1
```

**macOS/Linux:**

```bash
python3.12 -m venv .venv

source .venv/bin/activate
```

### 16.3 Instalar dependências

```bash
python -m pip install --upgrade pip

python -m pip install -r requirements.txt
```

### 16.4 Configurar variáveis de ambiente

**Windows:**

```powershell
Copy-Item .env-example .env
```

**macOS/Linux:**

```bash
cp .env-example .env
```

Configure as credenciais necessárias no arquivo `.env`.

Exemplo:

```env
LLM_PROVIDER=google

LLM_MODEL=gemini-3.8-flash

LLM_API_KEY=sua_chave_de_api

LLM_TIMEOUT_SECONDS=90

LLM_MAX_RETRIES=2

GITHUB_TOKEN=
```

A aplicação também permite configurar o provedor, o modelo e a chave diretamente na interface.

### 16.5 Construir a imagem Docker do sandbox

Na raiz do projeto:

```bash
docker build -t ai-issue-resolver-sandbox:latest -f docker/Dockerfile docker/
```

Verifique se o Docker está funcionando:

```bash
docker info
```

**Observação:** existem duas imagens Docker com funções diferentes:

- `Dockerfile` da raiz: imagem da aplicação Streamlit utilizada no deploy.
- `docker/Dockerfile`: imagem dos ambientes isolados utilizados na execução do código dos repositórios.

## 17. Execução

### 17.1 Executar a interface

Na raiz do projeto:

```bash
streamlit run app/main.py
```

A aplicação estará disponível localmente em:

```text
http://localhost:8501
```

### 17.2 Executar os testes automatizados

```bash
python -m pytest -q
```

### 17.3 Executar o benchmark pelo terminal

O comando abaixo utiliza o snapshot padrão da issue #7661 e adiciona os casos #7652 e #7659:

```bash
python -m src.experiment \
    --out results/three-cases \
    --case fixtures/cases/psf-requests-issue-7652.json \
    --case fixtures/cases/psf-requests-issue-7659.json
```

A execução utiliza as três arquiteturas, com Docker como backend padrão.

Os resultados são armazenados em:

```text
results/
├── runs/
└── report.md
```

As rubricas e os testes privados ficam em armazenamento separado, fora do Git.

## 18. Deploy e utilização

A aplicação está disponível publicamente por meio do deploy:

**[https://issues.diegoponte.dev/](https://issues.diegoponte.dev/)**

### Fluxo de utilização

1. Acesse a aplicação.
2. Configure o provedor e o modelo de IA.
3. Selecione a biblioteca disponível.
4. Aguarde a descoberta e classificação das issues.
5. Escolha os problemas que participarão do experimento.
6. Configure ou confirme os limites computacionais.
7. Autorize a execução das três arquiteturas.
8. Acompanhe a execução e consulte os resultados.
9. Baixe o relatório comparativo em Markdown.

### Requisitos da infraestrutura de deploy

A aplicação utiliza Docker para executar código em containers isolados.

Por isso, o ambiente hospedado precisa disponibilizar Docker Engine e permitir que a aplicação crie os containers de sandbox.

O container da interface inclui o Docker CLI, mas não incorpora o Docker Engine.

### Segurança das credenciais

Na interface, a chave de API é recebida como campo protegido e mantida no estado da sessão, sem ser gravada no `.env` ou nos arquivos do projeto.

Quando utilizada no deploy, a chave é processada pelo servidor da aplicação. Portanto, utilize somente uma instalação cujo operador seja confiável.

### Apresentação do projeto

O PDF da apresentação deve ser incluído no repositório, preferencialmente em:

```text
docs/apresentacao.pdf
```

## 19. Limitações e trabalhos futuros

### Limitações atuais

- Catálogo experimental restrito a uma biblioteca Python.
- Quantidade reduzida de issues avaliadas.
- Resultados sujeitos à variabilidade dos modelos de linguagem.
- Custo de geração de testes e rubricas pode ser elevado.
- Edição de arquivos completos pode aumentar o consumo de tokens.
- Comunicação multiagente pode introduzir sobrecarga de coordenação.
- Isolamento Docker representa uma camada de proteção, não uma garantia absoluta contra código malicioso.

### Trabalhos futuros

- Ampliar o catálogo de bibliotecas Python.
- Aumentar a quantidade de issues no benchmark.
- Realizar múltiplas execuções por caso.
- Investigar estratégias de redução de contexto e tokens.
- Implementar edições pontuais de arquivos em vez de substituições completas.
- Aprimorar a comunicação entre agentes.
- Comparar diferentes modelos de linguagem.
- Expandir a utilização do protocolo A2A.
- Aprimorar a avaliação independente e os mecanismos de segurança.

---

## Considerações finais

O AI Issue Resolver demonstra a aplicação de conceitos de IA Agêntica em um problema real de engenharia de software.

A implementação das três arquiteturas permitiu investigar como diferentes estratégias de orquestração influenciam a capacidade de resolução, o consumo de recursos e o custo computacional.

Os experimentos demonstraram que uma arquitetura mais complexa não necessariamente apresenta melhores resultados. No benchmark principal, o Workflow alcançou a maior taxa de aprovação e o menor custo médio.

Além da resolução automatizada, o projeto incorpora ferramentas controladas, ambientes isolados, avaliação independente, testes privados e métricas de desempenho.

Dessa forma, o objetivo não é apenas produzir uma possível correção, mas verificar se ela realmente resolve o problema, preserva funcionalidades existentes e justifica os recursos utilizados.

**AI Issue Resolver — da identificação do problema à validação da solução.**

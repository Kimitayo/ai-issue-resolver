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

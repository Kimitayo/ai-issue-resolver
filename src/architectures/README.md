# Workflow e agente único

`WorkflowResolver` e `SingleAgentResolver` implementam `resolve(case, tools, budget)` e retornam
`ResolutionResult`. O orquestrador já chama as duas arquiteturas com o mesmo modelo e orçamento
do multiagente. Cada execução recebe um workspace novo e as seis operações públicas de
`WorkspaceTools`. O resolvedor recebe uma issue congelada, conforme a política de seleção para
bugs funcionais e regressões de baixo escopo.

| Arquitetura | Sequência |
|---|---|
| Workflow | Inventário e linha de base → plano → busca e leitura → proposta → edição → testes → diff. A falha de edição ou teste retorna à investigação dentro do limite de tentativas. |
| Agente único | Um grafo alterna decisão do modelo e execução da ação. O modelo escolhe a ordem das ferramentas, pode revisar a estratégia pelas observações e decide quando pedir o encerramento. O harness exige verificação pública e diff para entregar o candidato. |

## Demonstração local

Com as dependências do projeto instaladas, execute a partir da raiz do repositório.

```bash
python -m src.architectures.demo
python -m pytest -q tests/test_workflow_single.py
```

O demo usa respostas roteirizadas com tokens simulados. Primeiro, reproduz a divisão por zero
na versão original da fixture. Depois, executa as duas arquiteturas em cópias distintas, coleta
os diffs e os reaplica em workspaces de avaliação limpos. O pytest verifica que `average([])`
retorna `None` e que `average([2, 4])` continua retornando `3`. A saída inclui dois resultados
JSON e o código de saída da verificação da fixture. Os logs mostram a ordem das etapas.

O orquestrador `python -m src.experiment` reutiliza a fábrica Gemini do projeto com
`LLM_MODEL` e `GOOGLE_API_KEY` ou `GEMINI_API_KEY`. O ambiente atual desse comando é o
placeholder local da fixture. Para executar código gerado em bibliotecas reais, use o
`EnvironmentManager` isolado exigido pelo [contrato de integração](../../docs/integration.md).

## Orçamento e critérios de saída

- Uma tentativa corresponde a um lote de edições. Leituras e testes consomem chamadas de
  ferramenta. Um erro devolvido pelo workspace também conta. O agente tem limite de decisões
  para encerrar mesmo quando propõe argumentos inválidos repetidamente.
- O tempo de parede é verificado antes e depois das chamadas. A espera pelo modelo é limitada
  ao tempo restante. Uma chamada síncrona de workspace em andamento depende do timeout e do
  cancelamento do executor. O supervisor do experimento deve impor o prazo no processo isolado.
- Os totais de entrada e saída vêm dos metadados do provedor. Se faltarem metadados, a execução
  para com métricas de tokens indisponíveis. O Gemini recebe o limite de saída ainda disponível.
  O custo fica nulo para o consolidador e a entrada e o raciocínio do provedor podem levar
  uma chamada acima do teto, detectado na resposta.
- `candidate` exige um diff não vazio das edições e a verificação pelo comando público padrão.
  O código pytest 5 indica que nenhum teste foi coletado. Nesse caso, o patch segue para
  avaliação independente com a ausência de cobertura pública registrada no diagnóstico.
  Falhas de testes podem motivar revisão enquanto houver tentativas.
- O modelo recebe apenas dados públicos, delimitados em JSON, e decisões validadas por schema.
  Edições se limitam a fontes Python existentes lidas integralmente. Caminhos de testes,
  inicialização e avaliação privada são protegidos. A validação de caminhos e do seletor
  pytest complementa o isolamento do workspace, responsável por bloquear escapes, rede e segredos.

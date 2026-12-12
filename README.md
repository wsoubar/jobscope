# JobScope

Projeto de portfólio de engenharia de IA aplicada. O JobScope lê fontes sintéticas de um sistema de faturamento COBOL/JCL e gera um mapa auditável de dependências em JSON pela CLI.

## Demonstração

Requer Python 3.10 ou superior. Execute na raiz do repositório. O fluxo determinístico, a simulação e os testes usam apenas a biblioteca padrão.

```sh
python3 -m jobscope map examples/billing/source
python3 -m jobscope evaluate examples/billing/source \
  --reference examples/billing/reference.json \
  --simulation examples/billing/simulated.json
python3 -m unittest discover -s tests -v
```

O exemplo tem um job de faturamento. A etapa `CALC` lê clientes e gera faturas. A etapa `POST` lê as faturas e gera o razão contábil. O [gabarito manual](examples/billing/reference.json) explica a evidência de cada relação esperada.

| Avaliação no mesmo gabarito | Corretas | Falsas | Ausentes |
| --- | ---: | ---: | ---: |
| Regras | 6 | 0 | 1 |
| Regras com sugestões simuladas | 7 | 1 | 0 |

A resposta simulada sugere corretamente `CALC → POST`. Ela também inverte esse fluxo usando linhas reais. Essa conclusão é falsa no gabarito e continua pendente de revisão. Uma terceira sugestão cita a linha 99 de um arquivo com 11 linhas. Ela é rejeitada como evidência inválida e contabilizada separadamente.

## Mapa e avaliação

As entidades usam identificadores `step:JOB/ETAPA`, `program:PROGRAMA` e `dataset:DATASET`. Cada relação traz origem, destino, tipo, método e evidências com caminho relativo à pasta de fontes, intervalo inclusivo de linhas a partir de 1 e trecho literal.

- `facts` reúne as relações determinísticas `executes`, `reads` e `writes`.
- `suggestions` reúne inferências com justificativa e `review_status: pending`. O tipo `feeds` representa uma hipótese de fluxo de dados de uma etapa anterior para outra.
- `rejected_suggestions` preserva as propostas com estrutura inválida, evidência inválida ou duplicação de um fato.
- A avaliação compara triplas de origem, tipo e destino. Ela lista as relações corretas, falsas e ausentes para cada abordagem. A classificação depende da cobertura do gabarito manual. A validação do trecho confirma a citação. A revisão humana avalia se a citação sustenta a conclusão.

## Subconjunto suportado

- **JCL.** Declarações nomeadas `//NOME JOB`, `//ETAPA EXEC PGM=NOME` e `//DDNAME DD DSN=DATASET`, cada uma em uma linha. O `PGM` e o `DSN` precisam ser o primeiro operando. O dataset deve ser literal. O JobScope usa a declaração DD da própria etapa e trata nomes de job e de etapa como identificadores únicos no corpus.
- **COBOL.** Um `PROGRAM-ID. NOME.` por arquivo e uma declaração `SELECT ARQUIVO ASSIGN TO DDNAME.` por linha na seção `FILE-CONTROL`. Na `PROCEDURE DIVISION.`, reconhece `OPEN INPUT|OUTPUT|I-O|EXTEND ARQUIVO` com um arquivo por linha. `I-O` indica leitura e gravação, e `EXTEND` indica gravação. A direção representa o modo de abertura declarado.
- O analisador aceita fontes UTF-8 com extensões `.jcl`, `.cbl` e `.cob`. O COBOL sintético usa texto sem numeração de colunas. A associação ao dataset exige programa, `SELECT` e DD sem ambiguidade. A execução explícita da etapa é registrada mesmo quando o fonte do programa está ausente.
- O MVP deixa para etapas futuras formato fixo COBOL, `COPY`, chamadas dinâmicas, instruções multilinha, múltiplos arquivos no mesmo `OPEN`, expansão de PROC e INCLUDE, substituição de símbolos, DD concatenados e análise de condições ou execução efetiva. Use somente o subconjunto descrito. A interface web fica para uma etapa posterior.

## Integração com modelo

Configure `--model-command` com o comando de um adaptador que use o modelo de sua escolha. O JobScope executa o comando sem shell e envia pela entrada padrão um objeto JSON com instruções, esquema de resposta, fontes numeradas e fatos. O adaptador deve devolver pela saída padrão um único objeto JSON com uma lista `suggestions`. Cada sugestão contém `origin`, `destination`, `type`, `rationale` e `evidence`. Cada evidência contém `path`, `start_line`, `end_line` e `snippet`. O adaptador gerencia o provedor, a configuração e as credenciais. O [JSON simulado](examples/billing/simulated.json) exemplifica o contrato de resposta.

```sh
python3 -m jobscope evaluate examples/billing/source \
  --reference examples/billing/reference.json \
  --model-command 'python3 /caminho/do/adaptador.py'
```

A CLI valida os campos, exige dois intervalos de evidência distintos e verifica se os caminhos, linhas e trechos correspondem às fontes carregadas. O prazo de execução do adaptador é de 120 segundos.

A demonstração é **simulada**. O protocolo do adaptador foi exercitado com um subprocesso de teste que devolve a resposta sintética. A opção `--model-command` identifica a origem como `model_adapter`. A validação com um modelo real e o registro de erros de um modelo real estão pendentes.

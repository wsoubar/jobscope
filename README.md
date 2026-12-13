# JobScope

O JobScope inventaria jobs e etapas COBOL/JCL, extrai relações com evidências e prepara uma revisão humana. A CLI gera JSON, Markdown com Mermaid e CSV. O fluxo é local e usa apenas a biblioteca padrão do Python 3.10 ou superior.

## Demonstração

Execute na raiz do repositório. Gere os artefatos fora do repositório e abra o Markdown em um leitor com suporte a Mermaid.

```sh
saida=$(mktemp -d)
fonte=examples/billing/source

python3 -m jobscope map "$fonte" > "$saida/mapa.json"
python3 -m jobscope report "$saida/mapa.json" > "$saida/mapa.md"
python3 -m jobscope review-export "$saida/mapa.json" > "$saida/revisao.csv"

python3 -m jobscope review-import "$saida/mapa.json" examples/billing/review.csv \
  --source "$fonte" > "$saida/mapa-revisado.json"
python3 -m jobscope report "$saida/mapa-revisado.json" > "$saida/mapa-revisado.md"

python3 -m jobscope evaluate "$fonte" --reference examples/billing/reference.json
python3 -m unittest discover -s tests -v
```

A revisão incluída demonstra o formato com decisões escritas para o exemplo sintético. Para fazer sua revisão, preencha o CSV exportado e passe esse arquivo a `review-import` no lugar do exemplo. Os comandos escrevem na saída padrão. Use caminhos diferentes para o mapa original e o revisado.

## Mapa e revisão

O JSON contém `schema_version`, `jobs`, `facts` e `pending`. O inventário guarda a ordem das etapas, o programa ou PROC observado, os DDs e a condição `COND` declarada quando reconhecida. Cada evidência contém caminho relativo à raiz de fontes, intervalo inclusivo a partir de 1 e trecho literal. O mapa registra declarações estáticas. O modo de abertura COBOL indica a direção declarada. A execução efetiva depende do ambiente e das condições do job.

O mapa revisado preserva a extração e acrescenta `reviews` e `reviewed_relations`. A lista efetiva inclui também fatos sem decisão. Consulte `reviews` para distinguir as relações avaliadas. O Markdown mostra um diagrama por job, seguido das tabelas de etapas, relações e pendências. Uma aresta tracejada representa uma pendência em aberto com os dois extremos conhecidos.

No CSV UTF-8, preserve os identificadores e as evidências exportadas. Preencha `decision` e `justification`, mantendo em branco a decisão dos itens que ainda não examinou.

| Decisão | Efeito |
| --- | --- |
| `confirmed` | Registra a confirmação. |
| `qualified` | Registra a confirmação com a condição ou ressalva descrita na justificativa. |
| `corrected` | Substitui um fato ou resolve uma pendência com a relação indicada em `new_origin`, `new_type` e `new_destination`. |
| `contradicted` | Retira a relação da lista efetiva ou registra a rejeição da pendência. |
| `insufficient` | Registra que falta evidência e mantém uma pendência em aberto. |
| `added` | Em uma linha `new` sem identificador, acrescenta uma relação com os três campos `new_*` ou uma anotação com esses campos vazios. |

Use `extra_evidence` para citar uma ou mais fontes. Exemplo de célula JSON:

```json
[{"path":"billing.jcl","start_line":12,"end_line":15},{"path":"invoice.cpy","start_line":1,"end_line":3}]
```

A CLI verifica as referências contra a mesma raiz fornecida a `map`. Ela recupera os trechos diretamente dos arquivos e rejeita linhas inexistentes, fontes fora da raiz, IDs desconhecidos, duplicatas e revisões inválidas. Validade da citação e correção da conclusão são verificações distintas.

## Avaliação do exemplo sintético

O [gabarito manual](examples/billing/reference.json) descreve 10 relações de faturamento. A extração identifica **7 corretas, 0 falsas e 3 ausentes**. As três ausentes são o fluxo entre duas etapas e a leitura e gravação do utilitário de ordenação. A revisão de exemplo acrescenta essas três relações. O extrator abre uma pendência pela fonte do utilitário, uma pelos cartões de controle e uma pela PROC sem expansão. A revisão também cruza o filtro de posição no JCL com o campo correspondente no copybook e deixa a semântica do valor pendente de confirmação.

## Subconjunto suportado

- **JCL.** Declarações `JOB`, `EXEC` e `DD`, com continuação de operandos após vírgula. Reconhece `PGM`, referências literais a PROC com ou sem `PROC=`, `COND` simples e DD com `DSN` literal como primeiro operando, inclusive geração relativa. Preserva cartões inline em `DD *` como evidência. Jobs precisam de nomes únicos no corpus e etapas precisam de nomes únicos no job.
- **COBOL.** Fontes UTF-8 `.cbl` e `.cob`, sem numeração de colunas, um `PROGRAM-ID` por arquivo, `SELECT ARQUIVO ASSIGN TO DDNAME.` no `FILE-CONTROL` e `OPEN INPUT|OUTPUT|I-O|EXTEND ARQUIVO` com um arquivo por linha. A associação requer programa, SELECT e DD sem ambiguidade. Copybooks `.cpy` são aceitos como evidência de revisão.
- **Limites.** Expansão de PROC e INCLUDE, símbolos JCL, resolução física de gerações, formato fixo COBOL/JCL com numeração, expansão de copybooks, interpretação de cartões de utilitários e avaliação de condições ficam fora do subconjunto. O inventário registra as declarações reconhecidas e as lacunas detectadas. A ausência de pendência não garante cobertura de construções que o parser ainda não reconhece.

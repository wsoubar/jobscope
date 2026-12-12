# Repository Guidelines

## Eficiência no uso de tokens

Siga as orientações de [eficiência no uso de tokens](eficiencia-de-tokens.md) ao investigar, executar e comunicar tarefas neste repositório.

## Estrutura do projeto

- `jobscope/rules.py` lê as fontes e extrai relações determinísticas de COBOL e JCL.
- `jobscope/assisted.py` executa o adaptador externo e valida as sugestões e suas evidências.
- `jobscope/__main__.py` implementa a CLI, a saída JSON e a comparação com o gabarito.
- `examples/billing/` contém as fontes sintéticas em `source/`, o gabarito manual em `reference.json` e a resposta simulada em `simulated.json`. Os testes ficam em `tests/`.

## Execução e desenvolvimento

Use Python 3.10 ou superior. Rode os comandos na raiz do repositório. A CLI executa diretamente, sem etapa de build ou instalação de dependências.

```sh
python3 -m jobscope map examples/billing/source
python3 -m jobscope evaluate examples/billing/source \
  --reference examples/billing/reference.json \
  --simulation examples/billing/simulated.json
python3 -m unittest discover -s tests -v
```

`map` gera o mapa determinístico. `evaluate` compara as regras com o fluxo assistido usando o mesmo gabarito. O último comando executa a suíte de testes.

## Estilo e contratos

Use quatro espaços por nível de indentação, `snake_case` para módulos e funções e `UPPER_CASE` para constantes. Siga o estilo do código existente. O repositório ainda não configura formatador ou linter.

Preserve os campos JSON consumidos pela CLI e o caminho relativo, o intervalo inclusivo a partir de 1 e o trecho literal de cada evidência. Mantenha fatos, sugestões pendentes e rejeições nas respectivas listas. Use somente fontes e dados sintéticos. Mantenha credenciais na configuração externa do adaptador.

## Testes

Use `unittest`, com arquivos `test_*.py` e métodos `test_*`. Ao alterar regras ou validação de evidências, cubra o comportamento afetado e revise o gabarito manual quando a mudança modificar uma relação esperada. Verifique a CLI com os exemplos. Os testes devem rodar sem modelo ou credenciais. Identifique saídas simuladas ao relatar resultados. Não há meta numérica de cobertura definida.

## Commits e pull requests

O repositório ainda não tem histórico de commits. Quando autorizado a registrar mudanças, use mensagens curtas e descritivas. Em pull requests, descreva o comportamento alterado, informe os comandos executados e vincule a issue quando houver. Destaque mudanças no contrato JSON ou no subconjunto COBOL/JCL e atualize o README quando necessário.

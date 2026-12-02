# AMAZING-6G · Intent → Slice Selection (PoC)

Prova de conceito que recebe um intent e decide, com MCDM, se reutiliza, ajusta ou cria um network slice. O desenho e as decisões estão em [CLAUDE.md](CLAUDE.md).

```bash
uv run pytest
```

## Dados

Os datasets ficam em `data/`, fora do Git. A origem, a data, o SHA-256 e a licença de cada ficheiro descarregado são registados em `data/MANIFEST.csv`.

### Milan (Telecom Italia)

Dados [from BigDataChallenge contest](http://www.telecomitalia.com/tit/en/bigdatachallenge.html), sob licença [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/):

- [Telecommunications - SMS, Call, Internet - MI](https://doi.org/10.7910/DVN/EGZHFV) (4 a 10 de novembro de 2013)
- [Milano Grid](https://doi.org/10.7910/DVN/QJWLFU)

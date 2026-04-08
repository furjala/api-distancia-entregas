# AGENTS.md

## Objetivo
Este repositório executa um job em Cloud Run para enriquecer entregas com distancia e tempo estimados usando Google Maps Routes API, gravando os resultados no BigQuery para consumo no Looker Studio.

## Regras de trabalho
- Este projeto deve permanecer isolado de outros repositórios e scripts legados.
- Nao salvar credenciais, tokens ou chaves em codigo, exemplos ou fixtures.
- Toda autenticacao GCP deve usar Service Account, Secret Manager e Workload Identity Federation.
- O job nao deve chamar a API de rotas quando o endereco final estiver marcado como `VERIFICAR`.
- O cache de rotas deve ser respeitado antes de qualquer chamada externa.
- Mudancas de schema devem ser refletidas primeiro em `sql/` e depois no codigo Python.
- Logs devem ser estruturados e suficientes para auditoria operacional.

## Convencoes
- Python 3.12.
- Entrypoint do job: `python -m app.main`.
- Tabelas analiticas padrao:
  - `analytics.entregas_enriquecidas`
  - `analytics.route_cache`
  - `analytics.store_locations`
- Variaveis de ambiente controlam projeto, dataset e parametros operacionais.

## Testes
- Toda regra de endereco, turno e normalizacao deve ter cobertura em `tests/`.
- Mudancas na integracao com Google Maps devem preservar compatibilidade com o payload de `ComputeRouteMatrix`.

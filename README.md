# API DISTANCIA DAS ENTREGAS

Pipeline em Python para reproduzir no BigQuery + Cloud Run o comportamento atual da automacao em Google Sheets/App Script: importar pedidos do Pulse, corrigir endereco via `Comments` quando necessario, calcular distancia e tempo no Google Maps com cache, enriquecer entregador/empresa e gerar metricas para o Looker Studio.

## O que foi reproduzido

O projeto agora segue a logica operacional compartilhada:

1. Le pedidos de `pulse-462923.dados_pos.Orders` com `Driver_ID IS NOT NULL`.
2. Filtra por `Location_Code` e intervalo de datas quando configurados.
3. Monta endereco usando `OrderStreetNumber`, `OrderStreetName`, `OrderCityName` e `OrderPostalCode`.
4. Se o endereco estiver vazio ou igual ao da loja, marca inicialmente `VERIFICAR PULSE`.
5. Para esses casos, consulta `Comments` em lotes de 100 pedidos e janela de 30 dias.
6. Extrai o endereco do `Comments` exatamente como hoje:
   - remove quebras de linha
   - colapsa espacos
   - remove o trecho `COBRAR DO CLIENTE...`
   - usa o restante inteiro como endereco
7. Se ainda nao houver endereco valido, mantem `VERIFICAR PULSE` e nao chama o Maps.
8. Consulta cache por `location_code + endereco_normalizado`.
9. Se nao houver cache, chama Google Maps Routes API e grava cache apenas para sucessos.
10. Classifica distancia com a mesma regra da planilha:
   - `DENTRO` quando `<= 5 km`
   - `FA` quando `> 5 km`
   - `VERIFICAR` quando nao houver rota valida
11. Enriquece entregador a partir de `Employees` e deriva empresa pelo nome/nickname.
12. Calcula hora, turno, semana, dia da semana e metricas agregadas por `data + driver + turno`.
13. Expõe `LOCALSTORE` exatamente como `Orders.Location_Code`, equivalente ao campo AK da planilha.

## Estrutura

```text
app/
infra/
sql/
tests/
.github/workflows/
AGENTS.md
README.md
Dockerfile
requirements.txt
```

## Tabelas

- Origem de pedidos: `pulse-462923.dados_pos.Orders`
- Origem de employees: `pulse-462923.dados_pos.Employees`
- Destino final: `pulse-462923.analytics.entregas_enriquecidas`
- View final para Looker: `pulse-462923.analytics.vw_entregas_enriquecidas_looker`
- Cache de rotas: `pulse-462923.analytics.route_cache`
- Cadastro de lojas/origens: `pulse-462923.analytics.store_locations`

## Variaveis de ambiente

| Variavel | Obrigatoria | Descricao |
|---|---|---|
| `GCP_PROJECT_ID` | sim | Projeto GCP de execucao |
| `SOURCE_ORDERS_TABLE` | nao | Default: `pulse-462923.dados_pos.Orders` |
| `SOURCE_EMPLOYEES_TABLE` | nao | Default: `pulse-462923.dados_pos.Employees` |
| `DESTINATION_TABLE` | nao | Default: `pulse-462923.analytics.entregas_enriquecidas` |
| `ROUTE_CACHE_TABLE` | nao | Default: `pulse-462923.analytics.route_cache` |
| `STORE_LOCATIONS_TABLE` | nao | Default: `pulse-462923.analytics.store_locations` |
| `GOOGLE_MAPS_API_KEY_SECRET` | sim | Nome do secret com a chave da Maps API |
| `TARGET_LOCATION_CODE` | nao | Filtra uma loja especifica, replicando a selecao do menu |
| `START_DATE` | nao | Data inicial `yyyy-mm-dd`, equivalente ao campo A3 do menu |
| `END_DATE` | nao | Data final `yyyy-mm-dd`; se vazio usa hoje/lookback |
| `LOOKBACK_HOURS` | nao | Fallback quando `START_DATE/END_DATE` nao forem informadas |
| `MAX_ORDERS_PER_RUN` | nao | Limita processamento por execucao |
| `COMMENTS_LOOKBACK_DAYS` | nao | Janela para buscar `Comments`, default `30` |
| `REQUESTS_PER_SECOND` | nao | Controle de taxa para a API |
| `ROUTES_TIMEOUT_SECONDS` | nao | Timeout HTTP |
| `LOG_LEVEL` | nao | Default `INFO` |

## BigQuery

Execute os scripts em `sql/` antes do primeiro deploy:

```bash
bq query --use_legacy_sql=false < sql/001_create_store_locations.sql
bq query --use_legacy_sql=false < sql/002_create_route_cache.sql
bq query --use_legacy_sql=false < sql/003_create_entregas_enriquecidas.sql
bq query --use_legacy_sql=false < sql/004_create_entregas_looker_view.sql
```

Cadastre as lojas em `analytics.store_locations`. O campo `location_code` deve bater com `Location_Code` da tabela `Orders`.

```sql
INSERT INTO `pulse-462923.analytics.store_locations`
  (location_code, store_name, store_address, normalized_address, latitude, longitude, active)
VALUES
  ('LOJA_001', 'Loja Centro', 'Rua Exemplo, 100, Sao Paulo, 01000-000', 'RUA EXEMPLO 100 SAO PAULO 01000 000', -23.55052, -46.633308, TRUE);
```

## Secret Manager

Crie o secret com a chave da Google Maps Routes API:

```bash
printf '%s' 'SUA_CHAVE' | gcloud secrets create GOOGLE_MAPS_API_KEY --data-file=-
```

Se o secret ja existir:

```bash
printf '%s' 'SUA_CHAVE' | gcloud secrets versions add GOOGLE_MAPS_API_KEY --data-file=-
```

Permissoes minimas para a Service Account do Cloud Run Job:

- `roles/bigquery.dataEditor`
- `roles/bigquery.jobUser`
- `roles/secretmanager.secretAccessor`

## Deploy manual

```bash
gcloud run jobs deploy api-distancia-entregas-job \
  --project=SEU_PROJETO \
  --region=us-central1 \
  --image=us-central1-docker.pkg.dev/SEU_PROJETO/SEU_REPOSITORIO/api-distancia-entregas:latest \
  --service-account=CLOUD_RUN_SERVICE_ACCOUNT_EMAIL \
  --set-env-vars=GCP_PROJECT_ID=SEU_PROJETO,SOURCE_ORDERS_TABLE=pulse-462923.dados_pos.Orders,SOURCE_EMPLOYEES_TABLE=pulse-462923.dados_pos.Employees,DESTINATION_TABLE=pulse-462923.analytics.entregas_enriquecidas,ROUTE_CACHE_TABLE=pulse-462923.analytics.route_cache,STORE_LOCATIONS_TABLE=pulse-462923.analytics.store_locations,GOOGLE_MAPS_API_KEY_SECRET=GOOGLE_MAPS_API_KEY,TARGET_LOCATION_CODE=LOJA_001,START_DATE=2026-04-01,END_DATE=2026-04-08,COMMENTS_LOOKBACK_DAYS=30 \
  --max-retries=1 \
  --tasks=1 \
  --task-timeout=3600s \
  --execute-now
```

## GitHub Actions com Workload Identity

Defina estes secrets no repositorio:

- `GCP_PROJECT_ID`
- `GCP_WORKLOAD_IDENTITY_PROVIDER`
- `GCP_SERVICE_ACCOUNT_EMAIL`
- `CLOUD_RUN_SERVICE_ACCOUNT_EMAIL`
- `ARTIFACT_REGISTRY_REPOSITORY`
- `SOURCE_ORDERS_TABLE`
- `SOURCE_EMPLOYEES_TABLE`
- `DESTINATION_TABLE`
- `ROUTE_CACHE_TABLE`
- `STORE_LOCATIONS_TABLE`
- `GOOGLE_MAPS_API_KEY_SECRET`
- `TARGET_LOCATION_CODE`
- `START_DATE`
- `END_DATE`
- `COMMENTS_LOOKBACK_DAYS`

## Regras operacionais refletidas no schema final

A tabela `analytics.entregas_enriquecidas` guarda:

- dados base do pedido e do endereco montado
- endereco final apos tentativa de correcao via `Comments`
- `distance_km` e `google_maps_time_minutes`
- `outbound_drive_time_minutes` como coluna V
- `run_time_somente_ida_minutes` como coluna W
- `distance_label` com `Verificar` quando nao houver rota valida
- `route_status` com `DENTRO`, `FA` ou `VERIFICAR`
- `localstore` exatamente igual a `Orders.Location_Code`
- nome do especialista e empresa inferida
- `hora`, `turno`, `semana`, `dia_semana`
- metricas `metric_y`, `faixa_ate_5km`, `faixa_5_a_7km`, `faixa_7_a_10km`
- agregados por grupo equivalentes a `AC` ate `AG` da planilha

## Regras V, W e Y

- `V = OutboundDriveTimeSecs / 60`
- `W = V / 2`
- `Y = 1 - X / W`
- `X` corresponde ao tempo calculado pelo Google Maps

## Testes

```bash
python3 -m pytest
```

## Observacoes

- O ambiente atual desta maquina nao permitiu rodar `python3 -m pytest` porque faltam os Command Line Tools do macOS.
- A logica de `Comments` foi migrada para o pipeline, nao reinterpretada: o texto limpo inteiro vira endereco.

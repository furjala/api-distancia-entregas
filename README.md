# API DISTANCIA DAS ENTREGAS

Pipeline em Python para enriquecer pedidos com distancia e tempo estimados entre loja e endereco de entrega usando Google Maps Routes API (`ComputeRouteMatrix`), com persistencia em BigQuery e execucao via Cloud Run Job.

## Arquitetura

1. O job le pedidos de `pulse-462923.dados_pos.Orders`.
2. Monta e normaliza o endereco de entrega.
3. Se o endereco montado for igual ao da loja, tenta extrair endereco correto de `comments`.
4. Se ainda nao houver endereco confiavel, marca o pedido como `VERIFICAR` e nao chama a API.
5. Consulta cache em `analytics.route_cache` usando `store_code + endereco_normalizado`.
6. Para misses de cache, chama a Google Maps Routes API com rate limiting e retry.
7. Salva o cache atualizado e faz upsert do resultado em `analytics.entregas_enriquecidas`.
8. O Looker Studio consome a tabela enriquecida no BigQuery.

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

## Variaveis de ambiente

| Variavel | Obrigatoria | Descricao |
|---|---|---|
| `GCP_PROJECT_ID` | sim | Projeto GCP de execucao |
| `SOURCE_ORDERS_TABLE` | nao | Default: `pulse-462923.dados_pos.Orders` |
| `DESTINATION_TABLE` | nao | Default: `pulse-462923.analytics.entregas_enriquecidas` |
| `ROUTE_CACHE_TABLE` | nao | Default: `pulse-462923.analytics.route_cache` |
| `STORE_LOCATIONS_TABLE` | nao | Default: `pulse-462923.analytics.store_locations` |
| `GOOGLE_MAPS_API_KEY_SECRET` | sim | Nome do secret com a chave da Maps API |
| `LOOKBACK_HOURS` | nao | Janela de leitura, default `72` |
| `MAX_ORDERS_PER_RUN` | nao | Limita processamento por execucao |
| `REQUESTS_PER_SECOND` | nao | Default `4` |
| `ROUTES_TIMEOUT_SECONDS` | nao | Timeout HTTP, default `30` |
| `LOG_LEVEL` | nao | Default `INFO` |

## BigQuery

Execute os scripts em `sql/` antes do primeiro deploy:

```bash
bq query --use_legacy_sql=false < sql/001_create_store_locations.sql
bq query --use_legacy_sql=false < sql/002_create_route_cache.sql
bq query --use_legacy_sql=false < sql/003_create_entregas_enriquecidas.sql
```

Cadastre as coordenadas das lojas em `analytics.store_locations`, por exemplo:

```sql
INSERT INTO `pulse-462923.analytics.store_locations`
  (store_code, store_name, formatted_address, normalized_address, latitude, longitude, active)
VALUES
  ('LOJA_001', 'Loja Centro', 'Rua Exemplo, 100, Sao Paulo - SP', 'RUA EXEMPLO 100 SAO PAULO SP', -23.55052, -46.633308, TRUE);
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
- `roles/run.invoker` apenas se houver orquestracao externa

## Deploy manual

### 1. Build da imagem

```bash
gcloud builds submit \
  --tag us-central1-docker.pkg.dev/SEU_PROJETO/SEU_REPOSITORIO/api-distancia-entregas:latest
```

### 2. Deploy do job

```bash
gcloud run jobs deploy api-distancia-entregas-job \
  --project=SEU_PROJETO \
  --region=us-central1 \
  --image=us-central1-docker.pkg.dev/SEU_PROJETO/SEU_REPOSITORIO/api-distancia-entregas:latest \
  --service-account=CLOUD_RUN_SERVICE_ACCOUNT_EMAIL \
  --set-env-vars=GCP_PROJECT_ID=SEU_PROJETO,SOURCE_ORDERS_TABLE=pulse-462923.dados_pos.Orders,DESTINATION_TABLE=pulse-462923.analytics.entregas_enriquecidas,ROUTE_CACHE_TABLE=pulse-462923.analytics.route_cache,STORE_LOCATIONS_TABLE=pulse-462923.analytics.store_locations,GOOGLE_MAPS_API_KEY_SECRET=GOOGLE_MAPS_API_KEY \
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
- `DESTINATION_TABLE`
- `ROUTE_CACHE_TABLE`
- `STORE_LOCATIONS_TABLE`
- `GOOGLE_MAPS_API_KEY_SECRET`

Fluxo do workflow:

1. Autentica no GCP via Workload Identity Federation.
2. Faz build da imagem Docker.
3. Envia a imagem para Artifact Registry.
4. Faz deploy do Cloud Run Job sem arquivo JSON de credencial.

## Regras de negocio implementadas

- Turnos:
  - almoco: `11:00` ate `16:59`
  - noite: `17:00` ate `23:59`
  - madrugada: `00:00` ate `05:00`
  - demais horarios: `fora_turno`
- Endereco:
  - monta o endereco a partir de campos do pedido
  - se ficar igual ao endereco da loja, tenta extrair destino de `comments`
  - se nao encontrar endereco alternativo confiavel, grava `VERIFICAR` e pula a API
- Cache:
  - chave = `store_code + endereco_normalizado`
  - hits de cache nao geram chamada externa
- Seguranca:
  - sem credenciais hardcoded
  - chave da Maps API lida do Secret Manager
  - Service Account dedicada no Cloud Run

## Testes

```bash
python -m pytest
```

## Observacoes importantes

- O codigo tenta mapear campos do pedido por aliases comuns, o que ajuda quando a tabela `Orders` possui nomes ligeiramente diferentes.
- Caso o schema da origem use nomes muito especificos, ajuste a lista de aliases em `app/pipeline.py`.
- O job faz `MERGE` na tabela final por `order_id` para permitir reprocessamento sem duplicacao.

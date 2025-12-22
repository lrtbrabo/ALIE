# Construindo Pipelines Declarativos com LSDP + Bundles: A Forma Correta

*Medallion Architecture, CDC, validação de dados — tudo explicado com código SQL de produção*

---

## O Ponto-Chave Deste Artigo

Nos artigos anteriores, falamos sobre [a visão](./parte_0_fundacao_moderna.md) e [como estruturar um bundle](./parte_1_asset_bundles.md). Agora vamos ao código.

Mas antes, uma verdade importante:

> **LSDP não é especial. É apenas mais um asset no seu bundle.**

Muita gente trata LSDP (Lakeflow Spark Declarative Pipelines, anteriormente Delta Live Tables) como algo separado — cria o pipeline na UI, escreve o código em notebooks, configura schedule manualmente.

**Esse não é o caminho moderno.**

O caminho correto: o pipeline é **declarado no bundle** e o código SQL fica **versionado no repositório**. Vamos ver como.

---

## O Projeto: Arquitetura Medallion Real

Nosso projeto processa dados de clientes e pedidos através de três camadas:

```
                    ┌─────────────────────────────────────────┐
                    │              LANDING ZONE               │
                    │   /Volumes/{catalog}/default/raw/       │
                    │   ├── customers/*.json (CDC events)     │
                    │   └── orders/*.json                     │
                    └─────────────────┬───────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              BRONZE LAYER                                   │
│  Ingestão + Validação                                                       │
├─────────────────────────────────────────────────────────────────────────────┤
│  customers_raw → customers_validated → customers_clean / customers_quarantine│
│  orders_raw → orders_validated → orders_clean (silver) / orders_quarantine  │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              SILVER LAYER                                   │
│  Transformação + CDC                                                        │
├─────────────────────────────────────────────────────────────────────────────┤
│  customers (SCD Type 1 via AUTO CDC)                                        │
│  orders_clean (filtrado e tipado)                                           │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                               GOLD LAYER                                    │
│  Agregação + Analytics                                                      │
├─────────────────────────────────────────────────────────────────────────────┤
│  customer_summary (materialized view)                                       │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Bronze Layer: Ingestão com Auto Loader

O primeiro passo é trazer os dados para o Lakehouse. Veja `src/bronze/orders.sql`:

```sql
-- Bronze Layer: Orders Data Ingestion and Validation
-- Validation logic is defined ONCE in orders_validated, then split into clean/quarantine

-- Raw orders data ingested from JSON files using Auto Loader
CREATE OR REFRESH STREAMING TABLE ${catalog}.bronze.orders_raw
  COMMENT "Raw orders data ingested from JSON files"
  TBLPROPERTIES (
    "quality" = "bronze",
    "pipelines.reset.allowed" = false  -- Prevent accidental full refreshes
  )
AS
SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file
FROM STREAM read_files(
  "${source}/orders",
  format => 'json'
);
```

### O Que Está Acontecendo

**`CREATE OR REFRESH STREAMING TABLE`**: Cria uma tabela de streaming que processa dados incrementalmente.

**`${catalog}` e `${source}`**: Variáveis passadas pelo bundle (lembra do `configuration` no pipeline YAML?).

**`read_files()` com STREAM**: Auto Loader! Processa apenas arquivos novos a cada execução.

**`_metadata.file_name`**: Metadado automático — sabe de qual arquivo cada registro veio.

**`pipelines.reset.allowed = false`**: Segurança! Impede refresh acidental que reprocessaria tudo.

---

## Bronze Layer: Validação Centralizada

Aqui está o padrão mais importante do projeto. Em vez de validar em vários lugares, centralizamos:

```sql
-- Intermediate validation layer - defines validation rules ONCE
-- Both orders_clean (silver) and orders_quarantine read from this table
CREATE OR REFRESH STREAMING TABLE ${catalog}.bronze.orders_validated
  COMMENT "Order records with validation flags - source for clean and quarantine tables"
  TBLPROPERTIES ("quality" = "bronze")
AS
SELECT
  *,
  -- Parse timestamp for validation
  timestamp(order_timestamp) AS parsed_order_timestamp,

  -- Validation flag: true if ALL conditions pass
  (
    customer_id IS NOT NULL
    AND timestamp(order_timestamp) > "2020-01-01"
  ) AS is_valid,

  -- Collect all validation errors for quarantine analysis
  ARRAY_COMPACT(ARRAY(
    CASE WHEN customer_id IS NULL THEN 'missing_customer_id' END,
    CASE WHEN NOT (timestamp(order_timestamp) > "2020-01-01") THEN 'invalid_timestamp' END
  )) AS validation_errors
FROM STREAM ${catalog}.bronze.orders_raw;
```

### O Padrão de Validação

1. **Uma tabela intermediária** (`orders_validated`) aplica TODAS as regras
2. **Flag `is_valid`** indica se o registro passou
3. **Array `validation_errors`** lista o que falhou (para debugging)
4. **Downstream** filtra por `is_valid`

**Por que esse padrão?**
- Regras de validação definidas em **um único lugar**
- Fácil adicionar/remover validações
- Quarantine tem contexto do que falhou

---

## Bronze Layer: Clean vs Quarantine

Com a validação centralizada, separar é trivial:

```sql
-- Clean table: only valid records proceed to silver layer
CREATE OR REFRESH STREAMING TABLE ${catalog}.bronze.customers_clean
  (
    -- Critical validation - fail the update if violated
    CONSTRAINT valid_id EXPECT (customer_id IS NOT NULL) ON VIOLATION FAIL UPDATE,
    -- Track metrics (should always pass since we filter by is_valid)
    CONSTRAINT all_valid EXPECT (is_valid = true)
  )
  COMMENT "Validated CDC events ready for processing. Invalid rows sent to customers_quarantine."
  TBLPROPERTIES ("quality" = "bronze")
AS
SELECT * FROM STREAM ${catalog}.bronze.customers_validated
WHERE is_valid = true;
```

### Expectations (Data Quality)

```sql
CONSTRAINT valid_id EXPECT (customer_id IS NOT NULL) ON VIOLATION FAIL UPDATE
```

| Ação | Comportamento |
|------|---------------|
| `FAIL UPDATE` | Para o pipeline se violar |
| `DROP ROW` | Remove a linha e continua |
| (nenhuma) | Registra métrica mas processa |

**Estratégia do projeto**:
- `FAIL UPDATE` para validações críticas (se `customer_id` for NULL, algo está muito errado)
- Constraints informativos para tracking (`all_valid EXPECT (is_valid = true)`)

---

## Bronze Layer: CDC de Clientes

Clientes chegam como eventos CDC (Create, Update, Delete). Veja `src/bronze/customers.sql`:

```sql
-- Raw CDC events ingested from JSON files
CREATE OR REFRESH STREAMING TABLE ${catalog}.bronze.customers_raw
  COMMENT "Raw CDC events for customer data"
  TBLPROPERTIES (
    "quality" = "bronze",
    "pipelines.reset.allowed" = false
  )
AS
SELECT
  *,
  current_timestamp() AS processing_time,
  _metadata.file_name AS source_file
FROM STREAM read_files(
  "${source}/customers",
  format => 'json'
);
```

### Validação de CDC (mais complexa)

```sql
CREATE OR REFRESH STREAMING TABLE ${catalog}.bronze.customers_validated
  COMMENT "Customer records with validation flags"
  TBLPROPERTIES ("quality" = "bronze")
AS
SELECT
  *,
  -- Convert Unix timestamp to proper timestamp for sequencing
  CAST(from_unixtime(timestamp) AS timestamp) AS timestamp_datetime,

  -- Validation flag: true if ALL conditions pass
  (
    operation IS NOT NULL
    AND (name IS NOT NULL OR operation = 'DELETE')
    AND (
      (address IS NOT NULL AND city IS NOT NULL AND state IS NOT NULL AND zip_code IS NOT NULL)
      OR operation = 'DELETE'
    )
    AND (
      rlike(email, '^([a-zA-Z0-9_\\-\\.]+)@([a-zA-Z0-9_\\-\\.]+)\\.([a-zA-Z]{2,5})$')
      OR operation = 'DELETE'
    )
  ) AS is_valid,

  -- Collect all validation errors for quarantine analysis
  ARRAY_COMPACT(ARRAY(
    CASE WHEN operation IS NULL THEN 'missing_operation' END,
    CASE WHEN NOT (name IS NOT NULL OR operation = 'DELETE') THEN 'missing_name' END,
    CASE WHEN NOT (
      (address IS NOT NULL AND city IS NOT NULL AND state IS NOT NULL AND zip_code IS NOT NULL)
      OR operation = 'DELETE'
    ) THEN 'incomplete_address' END,
    CASE WHEN NOT (
      rlike(email, '^([a-zA-Z0-9_\\-\\.]+)@([a-zA-Z0-9_\\-\\.]+)\\.([a-zA-Z]{2,5})$')
      OR operation = 'DELETE'
    ) THEN 'invalid_email' END
  )) AS validation_errors
FROM STREAM ${catalog}.bronze.customers_raw;
```

### Destaques da Validação CDC

**Tratamento especial para DELETE**:
```sql
(name IS NOT NULL OR operation = 'DELETE')
```
Operações DELETE não precisam de todos os campos — só do ID para identificar o registro a deletar.

**Conversão de timestamp**:
```sql
CAST(from_unixtime(timestamp) AS timestamp) AS timestamp_datetime
```
Dados chegam em Unix timestamp, convertemos para timestamp nativo para usar no `SEQUENCE BY` do CDC.

**Validação de email com regex**:
```sql
rlike(email, '^([a-zA-Z0-9_\\-\\.]+)@([a-zA-Z0-9_\\-\\.]+)\\.([a-zA-Z]{2,5})$')
```

---

## Silver Layer: CDC com AUTO CDC

Aqui está a mágica do LSDP. Em vez de escrever lógica complexa de merge, declaramos:

```sql
-- Silver Layer: Customer CDC Processing
-- Applies Change Data Capture (SCD Type 1) to maintain current customer state

-- Target table for CDC - maintains current state of customers
CREATE OR REFRESH STREAMING TABLE ${catalog}.silver.customers
  COMMENT "Current state of customers (SCD Type 1)";


-- CDC Flow: Apply changes from bronze to silver
CREATE FLOW customers_cdc_flow AS
AUTO CDC INTO ${catalog}.silver.customers
FROM STREAM ${catalog}.bronze.customers_clean
  KEYS (customer_id)
  APPLY AS DELETE WHEN operation = 'DELETE'
  SEQUENCE BY timestamp_datetime
  COLUMNS * EXCEPT (timestamp, _rescued_data, operation, processing_time, source_file)
  STORED AS SCD TYPE 1;
```

### Destrinchando o AUTO CDC

**`AUTO CDC INTO`**: "Aplique mudanças automaticamente nesta tabela"

**`KEYS (customer_id)`**: Chave primária para identificar registros

**`APPLY AS DELETE WHEN operation = 'DELETE'`**: Como identificar deleções nos eventos

**`SEQUENCE BY timestamp_datetime`**: Ordem de aplicação (importante quando eventos chegam fora de ordem!)

**`COLUMNS * EXCEPT (...)`**: Quais colunas manter na tabela final (exclui metadados operacionais)

**`STORED AS SCD TYPE 1`**: Slowly Changing Dimension Type 1 — sobrescreve valores antigos

### O Poder do Declarativo

**Sem AUTO CDC**, você precisaria:
```sql
-- MERGE manual (pseudocódigo)
MERGE INTO silver.customers AS target
USING (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY timestamp DESC) as rn
  FROM bronze.customers_clean
) AS source
ON target.customer_id = source.customer_id AND source.rn = 1
WHEN MATCHED AND source.operation = 'DELETE' THEN DELETE
WHEN MATCHED THEN UPDATE SET ...
WHEN NOT MATCHED AND source.operation != 'DELETE' THEN INSERT ...
```

**Com AUTO CDC**: 6 linhas declarativas. O LSDP cuida do resto.

---

## Silver Layer: Orders Clean

Para orders, não temos CDC — apenas limpeza e tipagem:

```sql
-- Silver Layer: Orders Data Transformation
CREATE OR REFRESH STREAMING TABLE ${catalog}.silver.orders_clean
  (
    CONSTRAINT valid_order_id EXPECT (order_id IS NOT NULL) ON VIOLATION FAIL UPDATE,
    CONSTRAINT all_valid EXPECT (is_valid = true)
  )
  COMMENT "Clean orders data with validated fields."
  TBLPROPERTIES ("quality" = "silver")
AS
SELECT
  order_id,
  parsed_order_timestamp AS order_timestamp,
  customer_id,
  notifications,
  is_valid
FROM STREAM ${catalog}.bronze.orders_validated
WHERE is_valid = true;
```

**Padrão**: Lê da tabela `_validated`, filtra `is_valid = true`, seleciona colunas finais.

---

## Gold Layer: Materialized Views

Para agregações e analytics, usamos Materialized Views:

```sql
-- Gold Layer: Customer Summary
CREATE OR REFRESH MATERIALIZED VIEW ${catalog}.gold.customer_summary
  COMMENT "Customer summary with derived metrics"
  TBLPROPERTIES ("quality" = "gold")
AS
SELECT
  customer_id,
  name,
  state,
  city,
  current_timestamp() AS last_refreshed
FROM ${catalog}.silver.customers;
```

### Streaming Table vs Materialized View

| Tipo | Processamento | Quando Usar |
|------|---------------|-------------|
| **Streaming Table** | Incremental | Ingestão, CDC, append-only |
| **Materialized View** | Full refresh | Agregações, joins, dados que precisam recalcular |

**No projeto**:
- Bronze/Silver: Streaming Tables (novos dados append)
- Gold: Materialized Views (agregações recalculadas)

---

## Como o Bundle Integra Tudo

Voltando ao `resources/pipeline_sdp_pipeline.yml`:

```yaml
resources:
  pipelines:
    pipeline_sdp_pipeline:
      name: "pipeline_sdp_${var.environment}"
      edition: "ADVANCED"
      serverless: true
      photon: true
      catalog: "${var.catalog}"
      schema: "${var.bronze_schema}"

      # Aqui está a conexão!
      libraries:
        - file:
            path: ../src/bronze/*.sql
        - file:
            path: ../src/silver/*.sql
        - file:
            path: ../src/gold/*.sql

      # Variáveis disponíveis no SQL
      configuration:
        source: "${var.volume_path}"
        catalog: "${var.catalog}"
        bronze_schema: "${var.bronze_schema}"
        silver_schema: "${var.silver_schema}"
        gold_schema: "${var.gold_schema}"
```

### O Fluxo Completo

1. **Bundle deploy** envia arquivos SQL para o workspace
2. **Pipeline** referencia esses arquivos via `libraries`
3. **Variáveis** do bundle são passadas via `configuration`
4. **SQL usa** `${catalog}`, `${source}`, etc.
5. **LSDP resolve** dependências e executa na ordem correta

---

## Deploy e Execução

### Deploy Local

```bash
# Valida o bundle (inclui validação do SQL!)
databricks bundle validate -t dev

# Deploy
databricks bundle deploy -t dev

# Executa o job (que triggera o pipeline)
databricks bundle run pipeline_sdp_job -t dev
```

### O Que Acontece

```
┌─────────────────────────────────────────────────────────────┐
│                      BUNDLE DEPLOY                          │
├─────────────────────────────────────────────────────────────┤
│  1. Upload src/**/*.sql para workspace                      │
│  2. Cria/atualiza pipeline_sdp_pipeline                     │
│  3. Cria/atualiza pipeline_sdp_job                          │
│  4. Configura schedule (pausado em dev)                     │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                       JOB RUN                               │
├─────────────────────────────────────────────────────────────┤
│  Task 1: setup_environment                                  │
│    → Cria catalog, schemas, volume                          │
│    → Gera dados de sample                                   │
│                                                             │
│  Task 2: refresh_pipeline                                   │
│    → Executa pipeline LSDP                                  │
│    → Processa bronze → silver → gold                        │
└─────────────────────────────────────────────────────────────┘
```

---

## Boas Práticas do LSDP

### 1. Centralize Validação

```
raw → validated (validação aqui!) → clean / quarantine
```

### 2. Use TBLPROPERTIES para Documentação

```sql
TBLPROPERTIES (
  "quality" = "silver",
  "owner" = "data-platform",
  "pii" = "true"
)
```

### 3. Variáveis Para Schemas

```sql
-- Evite
CREATE TABLE bronze.orders ...

-- Use
CREATE TABLE ${catalog}.${bronze_schema}.orders ...
```

### 4. COMMENT em Tudo

```sql
CREATE TABLE orders
  COMMENT "Pedidos validados prontos para analytics"
```

### 5. Expectations Estratégicos

- `FAIL UPDATE`: Violações que indicam problema grave
- `DROP ROW`: Dados ruins mas processamento pode continuar
- Sem ação: Apenas tracking de métricas

---

## O Ciclo de Desenvolvimento

```
┌─────────────────────────────────────────────────────────────┐
│                     DESENVOLVIMENTO                         │
├─────────────────────────────────────────────────────────────┤
│  1. Edita src/bronze/orders.sql                            │
│  2. databricks bundle validate -t dev                      │
│  3. databricks bundle deploy -t dev                        │
│  4. databricks bundle run pipeline_sdp_job -t dev          │
│  5. Verifica dados no catalog                              │
│  6. Itera até funcionar                                    │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ git commit && git push
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                        CI/CD                                │
├─────────────────────────────────────────────────────────────┤
│  7. PR criado                                              │
│  8. Workflow validate.yml executa                          │
│  9. Code review                                            │
│  10. Merge para main                                       │
│  11. Workflow deploy-prod.yml executa                      │
│  12. Produção atualizada!                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## Conclusão: LSDP Como Asset do Bundle

O ponto central deste artigo:

> **LSDP é poderoso, mas só atinge seu potencial quando integrado ao bundle.**

Separado:
- Código em notebook (difícil versionar)
- Configuração na UI (impossível versionar)
- Deploy manual (inconsistente)

Integrado:
- Código em arquivos `.sql` no Git
- Configuração em YAML no Git
- Deploy automatizado via CI/CD

**A declaratividade do LSDP se multiplica quando combinada com a declaratividade do bundle.**

---

## Próximo Artigo

**Parte 3: CI/CD profissional para Databricks**

Vamos ver os workflows do GitHub Actions que automatizam tudo — validação em PRs, deploy para dev, aprovação e deploy para produção.

---

*Este artigo faz parte de uma série sobre operações modernas de dados no Lakehouse.*

**Repositório do projeto:** [github.com/lrtbrabo/databricks-cicd-sample](https://github.com/lrtbrabo/databricks-cicd-sample)

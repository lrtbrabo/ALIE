# Por Que Databricks Asset Bundles Virou o Núcleo do Deploy no Lakehouse

*Desmistificando o databricks.yml — cada linha explicada com um projeto real de produção*

---

## O Problema Que Bundles Resolve

No [artigo anterior](./parte_0_fundacao_moderna.md), falamos sobre princípios: versionamento, IaC, deploy imutável. Agora vamos ver **como** isso funciona na prática.

Mas primeiro, vamos relembrar o problema:

### O Cenário "Antes"

```
Você: "Preciso criar um job igual ao de produção, mas para dev"

Opção 1: Clone manual no console
- Abre o job de prod
- Clica em "Clone"
- Muda o nome
- Muda o cluster (ops, esqueci de mudar)
- Muda o schedule
- Salva
- 2 semanas depois: "Por que dev e prod estão diferentes?"

Opção 2: Documentação
- Abre o Confluence
- Procura "Configuração Job Vendas"
- Encontra doc de 2022 (desatualizada)
- Tenta seguir
- Descobre que metade mudou
- Desiste e pergunta pro colega
```

### O Cenário "Depois"

```bash
# Deploy para dev
databricks bundle deploy -t dev

# Deploy para prod
databricks bundle deploy -t prd
```

**Mesmo código. Configuração declarada. Ambientes isolados.**

---

## Anatomia de um Bundle: O Projeto Real

Vamos usar um projeto real que processa dados de clientes e pedidos com arquitetura medallion:

```
pipeline_sdp/
├── databricks.yml                    # Configuração principal
├── resources/
│   ├── pipeline_sdp_pipeline.yml    # Pipeline LSDP
│   └── pipeline_sdp_job.yml         # Job orquestrador
├── src/
│   ├── bronze/
│   │   ├── customers.sql
│   │   └── orders.sql
│   ├── silver/
│   │   ├── customers.sql
│   │   └── orders.sql
│   └── gold/
│       └── customer_summary.sql
└── .github/workflows/
    ├── validate.yml
    ├── deploy-dev.yml
    └── deploy-prod.yml
```

---

## O Arquivo databricks.yml: Linha por Linha

Este é o coração do bundle. Vamos destrinchar cada seção:

```yaml
# Databricks Asset Bundle Configuration for pipeline_sdp
# This bundle deploys a Lakeflow Declarative Pipeline for the SDP Workshop

bundle:
  name: pipeline_sdp
  databricks_cli_version: ">=0.218.0"
```

### Seção `bundle`

| Campo | Descrição |
|-------|-----------|
| `name` | Identificador único do bundle. Usado em paths e nomes de recursos |
| `databricks_cli_version` | Versão mínima do CLI necessária |

**Por que importa**: O nome `pipeline_sdp` aparece em vários lugares — caminhos de deploy, prefixos de recursos em modo development, etc.

---

```yaml
# Include resource definitions
include:
  - resources/*.yml
```

### Seção `include`

Permite modularizar o bundle. Em vez de um arquivo gigante, você separa:
- Pipelines em `resources/pipeline_sdp_pipeline.yml`
- Jobs em `resources/pipeline_sdp_job.yml`

**Boa prática**: Um arquivo por tipo de recurso facilita code review e manutenção.

---

```yaml
# Sync configuration - files to upload to workspace
sync:
  include:
    - src/**/*.py
    - src/**/*.sql
```

### Seção `sync`

Define quais arquivos são enviados ao workspace Databricks durante o deploy.

| Pattern | O Que Inclui |
|---------|--------------|
| `src/**/*.py` | Todos os notebooks Python em src/ |
| `src/**/*.sql` | Todos os arquivos SQL em src/ |

**Importante**: Sem isso, o deploy sobe apenas as configurações, não o código.

---

```yaml
# Variables used across the bundle
variables:
  environment:
    description: "Environment name (dev, qa, prd)"
  catalog:
    description: "Unity Catalog name"
    default: "lrtbrabo_${var.environment}"
  bronze_schema:
    description: "Bronze layer schema name"
    default: "bronze"
  silver_schema:
    description: "Silver layer schema name"
    default: "silver"
  gold_schema:
    description: "Gold layer schema name"
    default: "gold"
  volume_path:
    description: "Volume path for source data"
    default: "/Volumes/${var.catalog}/default/raw"
  service_principal:
    description: "Service principal application ID for production run_as"
    default: ""
  schedule_pause_status:
    description: "Job schedule status (PAUSED or UNPAUSED)"
    default: "PAUSED"
```

### Seção `variables`

Variáveis permitem **parametrização** do bundle. Cada variável pode ter:
- `description`: Documentação
- `default`: Valor padrão (pode referenciar outras variáveis!)

**O poder da composição**:
```yaml
catalog: "lrtbrabo_${var.environment}"
# Se environment = "dev" → catalog = "lrtbrabo_dev"
# Se environment = "prd" → catalog = "lrtbrabo_prd"
```

**Variáveis disponíveis em todo o bundle**: Jobs, pipelines, SQL, Python — todos podem usar `${var.catalog}`, `${var.environment}`, etc.

---

```yaml
# Deployment targets
targets:
  # Development environment
  dev:
    mode: development
    workspace:
      host: https://adb-6313129442315904.4.azuredatabricks.net
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/dev
    run_as:
      service_principal_name: ${var.service_principal}
    variables:
      environment: "dev"
```

### Seção `targets`: Desenvolvimento

| Campo | Valor | Significado |
|-------|-------|-------------|
| `mode` | `development` | Prefixos `[dev]` nos nomes, validações relaxadas |
| `workspace.host` | URL do workspace | Onde o deploy acontece |
| `root_path` | Path dinâmico | Onde os arquivos ficam no workspace |
| `run_as` | Service Principal | Identidade de execução |
| `variables` | Override | Valores específicos para este ambiente |

**Detalhe importante sobre `root_path`**:
```yaml
root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/dev
```
Isso coloca os arquivos em uma pasta **do usuário/SP que faz o deploy**, evitando conflitos.

---

```yaml
  # Production environment
  prd:
    mode: production
    workspace:
      host: https://adb-6313129442315904.4.azuredatabricks.net
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/prd
    run_as:
      service_principal_name: ${var.service_principal}
    presets:
      tags:
        environment: production
        managed_by: databricks_asset_bundles
    variables:
      environment: "prd"
      schedule_pause_status: "UNPAUSED"
```

### Seção `targets`: Produção

**Diferenças críticas de `mode: production`**:

| Aspecto | Development | Production |
|---------|-------------|------------|
| Prefixos nos nomes | `[dev] pipeline_sdp` | `pipeline_sdp` |
| Validações | Relaxadas | Estritas |
| Proteções | Nenhuma | Não permite destroy acidental |

**A mágica de `presets.tags`**:
```yaml
presets:
  tags:
    environment: production
    managed_by: databricks_asset_bundles
```
Todos os recursos criados recebem essas tags automaticamente — facilita billing, auditoria e identificação.

**Override de schedule**:
```yaml
variables:
  schedule_pause_status: "UNPAUSED"
```
Em dev o schedule é pausado. Em prod, ativo. **Mesmo job, comportamento diferente.**

---

## Definindo Recursos: O Pipeline LSDP

Agora vamos ao `resources/pipeline_sdp_pipeline.yml`:

```yaml
resources:
  pipelines:
    pipeline_sdp_pipeline:
      name: "pipeline_sdp_${var.environment}"

      # Pipeline edition (CORE, PRO, or ADVANCED)
      edition: "ADVANCED"

      # Use serverless compute (recommended for 2025)
      serverless: true

      # Enable Photon acceleration for better performance
      photon: true

      # Catalog (required for serverless)
      catalog: "${var.catalog}"

      # Target schema
      schema: "${var.bronze_schema}"

      # Pipeline libraries - SQL transformation files organized by medallion layer
      libraries:
        - file:
            path: ../src/bronze/*.sql
        - file:
            path: ../src/silver/*.sql
        - file:
            path: ../src/gold/*.sql

      # Configuration variables passed to pipeline
      configuration:
        source: "${var.volume_path}"
        catalog: "${var.catalog}"
        bronze_schema: "${var.bronze_schema}"
        silver_schema: "${var.silver_schema}"
        gold_schema: "${var.gold_schema}"
        environment: "${var.environment}"

      # Pipeline mode
      continuous: false
      development: false
      channel: "CURRENT"
```

### Destaques do Pipeline

**Serverless + Photon**:
```yaml
serverless: true
photon: true
```
Recomendação para 2025: compute serverless com Photon habilitado. Sem gerenciar clusters.

**Libraries — referência aos arquivos SQL**:
```yaml
libraries:
  - file:
      path: ../src/bronze/*.sql
  - file:
      path: ../src/silver/*.sql
  - file:
      path: ../src/gold/*.sql
```
O pipeline lê todos os `.sql` nas pastas bronze, silver e gold. Ordem de dependências é resolvida automaticamente.

**Configuration — variáveis passadas ao código**:
```yaml
configuration:
  source: "${var.volume_path}"
  catalog: "${var.catalog}"
```
Essas variáveis ficam disponíveis no SQL como `${source}`, `${catalog}`, etc.

---

## Definindo Recursos: O Job Orquestrador

Agora `resources/pipeline_sdp_job.yml`:

```yaml
resources:
  jobs:
    pipeline_sdp_job:
      name: "pipeline_sdp_job_${var.environment}"

      # Email notifications
      email_notifications:
        on_failure:
          - lucas.brabo@databricks.com

      # Job schedule (paused in dev, active in prd at 3 AM UTC)
      schedule:
        quartz_cron_expression: "0 0 3 * * ?"  # Daily at 3 AM
        timezone_id: "UTC"
        pause_status: ${var.schedule_pause_status}

      # Maximum concurrent runs
      max_concurrent_runs: 1

      # Job tasks
      tasks:
        # Task 1: Run setup notebook to create catalog, schemas, and volume
        - task_key: setup_environment
          notebook_task:
            notebook_path: ../src/setup/setup.py
            base_parameters:
              environment: "${var.environment}"
          timeout_seconds: 3600
          retry_on_timeout: false
          max_retries: 2
          min_retry_interval_millis: 30000

        # Task 2: Refresh the pipeline (depends on setup completion)
        - task_key: refresh_pipeline
          depends_on:
            - task_key: setup_environment
          pipeline_task:
            pipeline_id: ${resources.pipelines.pipeline_sdp_pipeline.id}
            full_refresh: false
          timeout_seconds: 7200
          retry_on_timeout: false
          max_retries: 1
          min_retry_interval_millis: 60000

      # Timeout for entire job
      timeout_seconds: 10800

      # Tags
      tags:
        environment: "${var.environment}"
        project: "pipeline_sdp"
```

### Destaques do Job

**Schedule dinâmico**:
```yaml
schedule:
  quartz_cron_expression: "0 0 3 * * ?"
  pause_status: ${var.schedule_pause_status}
```
- Cron: Todo dia às 3h UTC
- Status: Variável! Em dev = PAUSED, em prod = UNPAUSED

**Dependência entre tasks**:
```yaml
tasks:
  - task_key: setup_environment
    # ... cria infraestrutura

  - task_key: refresh_pipeline
    depends_on:
      - task_key: setup_environment
    # ... só roda depois do setup
```

**Referência ao pipeline**:
```yaml
pipeline_task:
  pipeline_id: ${resources.pipelines.pipeline_sdp_pipeline.id}
```
O ID do pipeline é resolvido dinamicamente — você não precisa hardcodar.

**Políticas de retry**:
```yaml
max_retries: 2
min_retry_interval_millis: 30000  # 30 segundos entre tentativas
```
Resiliência configurada declarativamente.

---

## Deploy: Na Prática

### Validar

```bash
# Valida sintaxe e configuração
databricks bundle validate -t dev
```

Saída esperada:
```
Name: pipeline_sdp
Target: dev
Workspace:
  Host: https://adb-6313129442315904.4.azuredatabricks.net
  User: service-principal@xxx
  Path: /Users/xxx/.bundle/pipeline_sdp/dev

Validation OK!
```

### Deploy

```bash
# Deploy para dev
databricks bundle deploy -t dev

# Deploy para prod
databricks bundle deploy -t prd --auto-approve
```

O `--auto-approve` pula confirmação — essencial para CI/CD.

### Verificar

```bash
# Resumo do que foi deployado
databricks bundle summary -t dev
```

### Executar

```bash
# Executa o job
databricks bundle run pipeline_sdp_job -t dev
```

### Destruir (com cuidado!)

```bash
# Remove todos os recursos criados
databricks bundle destroy -t dev
```

---

## O Antes e Depois: Resumo Visual

### Antes (Manual)

```
┌─────────────────────────────────────────────────────────────┐
│                    CRIAÇÃO DE JOB                           │
├─────────────────────────────────────────────────────────────┤
│  1. Abrir console Databricks                                │
│  2. Navegar para Workflows                                  │
│  3. Clicar em Create Job                                    │
│  4. Preencher nome                                          │
│  5. Adicionar task                                          │
│  6. Configurar cluster                                      │
│  7. Configurar schedule                                     │
│  8. Adicionar notificações                                  │
│  9. Salvar                                                  │
│  10. Torcer para lembrar de fazer igual em prod             │
└─────────────────────────────────────────────────────────────┘
Tempo: ~20 minutos (se não errar nada)
Versionamento: Nenhum
Reprodutibilidade: "Tenta lembrar"
```

### Depois (Bundle)

```
┌─────────────────────────────────────────────────────────────┐
│                    CRIAÇÃO DE JOB                           │
├─────────────────────────────────────────────────────────────┤
│  1. vim resources/pipeline_sdp_job.yml                      │
│  2. git add . && git commit -m "Add job"                    │
│  3. git push origin dev                                     │
│  4. CI/CD faz o deploy automaticamente                      │
└─────────────────────────────────────────────────────────────┘
Tempo: ~5 minutos
Versionamento: Git
Reprodutibilidade: 100%
```

---

## Boas Práticas

### 1. Modularize os Recursos

```
resources/
├── pipelines/
│   ├── customers_pipeline.yml
│   └── orders_pipeline.yml
├── jobs/
│   ├── daily_etl.yml
│   └── hourly_refresh.yml
└── schemas/
    └── catalog_schemas.yml
```

### 2. Use Variáveis Para Tudo Que Muda Entre Ambientes

```yaml
variables:
  cluster_size:
    default: "Small"

targets:
  dev:
    variables:
      cluster_size: "Small"
  prd:
    variables:
      cluster_size: "Large"
```

### 3. Sempre Use `run_as` em Produção

```yaml
targets:
  prd:
    run_as:
      service_principal_name: ${var.service_principal}
```

Sem isso, os jobs rodam como o usuário que fez deploy — problema se essa pessoa sair da empresa.

### 4. Tags Padronizadas

```yaml
presets:
  tags:
    team: "data-platform"
    cost_center: "CC-001"
    environment: "${var.environment}"
```

Facilita billing, auditoria e organização.

### 5. Valide Antes de Deploy

```bash
databricks bundle validate -t prd && databricks bundle deploy -t prd
```

Se a validação falhar, o deploy nem começa.

---

## Conclusão: Bundles Como Linguagem Universal

**Databricks Asset Bundles** transforma a forma como você opera dados:

| Aspecto | Sem Bundles | Com Bundles |
|---------|-------------|-------------|
| **Criação** | Cliques | Código |
| **Versionamento** | Nenhum | Git |
| **Consistência** | "Depende de quem fez" | Garantida |
| **Deploy** | Manual | Automatizado |
| **Rollback** | "Faz de novo" | `git revert` |
| **Documentação** | Confluence | O próprio código |

O bundle se torna o **contrato** entre o time e a plataforma. Tudo que existe em produção está declarado no código.

---

## Próximo Artigo

**Parte 2: Construindo pipelines declarativos com LSDP + Bundles**

Vamos mergulhar no código SQL do pipeline. CDC, validação de dados, medallion architecture — tudo explicado com o código real do projeto.

---

*Este artigo faz parte de uma série sobre operações modernas de dados no Lakehouse.*

**Repositório do projeto:** [github.com/lrtbrabo/databricks-cicd-sample](https://github.com/lrtbrabo/databricks-cicd-sample)

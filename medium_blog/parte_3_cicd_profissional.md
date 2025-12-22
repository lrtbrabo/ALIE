# CI/CD Profissional para Databricks: Do Git ao Lakehouse em Produção

*A peça final da jornada: automatizando tudo com GitHub Actions — usando o código real do projeto*

---

## Introdução: O Último Passo

Chegamos ao final da jornada. Nos artigos anteriores, construímos:

1. [**A visão**](./parte_0_fundacao_moderna.md): IaC, Git como fonte da verdade, deploy imutável
2. [**A linguagem**](./parte_1_asset_bundles.md): Databricks Asset Bundles como núcleo do deploy
3. [**O código**](./parte_2_lsdp_bundles.md): LSDP integrado ao bundle com medallion architecture

Agora vamos conectar tudo em um **fluxo de CI/CD profissional**:

```
Commit → Validação → Deploy Dev → Aprovação → Deploy Prod
```

Ao final deste artigo, você terá um pipeline operacional completo — usando o código real do projeto.

---

## O Objetivo: Zero Intervenção Manual

O estado desejado é simples:

> **Nenhum ser humano deveria precisar clicar no console do Databricks para fazer deploy.**

Isso significa:
- Push para `dev` → deploy automático para ambiente de desenvolvimento
- Pull Request para `main` → validação automática do bundle
- Merge para `main` → deploy automático para produção

---

## Arquitetura do CI/CD: O Projeto Real

### Estrutura de Workflows

```
.github/
└── workflows/
    ├── validate.yml      # Valida PRs (dev + prd targets)
    ├── deploy-dev.yml    # Deploy para dev
    └── deploy-prod.yml   # Deploy para produção
```

### Visão Geral do Fluxo

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                              GITHUB                                           │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   ┌───────────┐        ┌───────────┐        ┌───────────┐                   │
│   │ feature/  │───PR──▶│    dev    │───PR──▶│   main    │                   │
│   │   branch  │        │   branch  │        │  branch   │                   │
│   └───────────┘        └─────┬─────┘        └─────┬─────┘                   │
│                              │                    │                          │
│                              ▼                    ▼                          │
│                        ┌───────────┐        ┌───────────┐                   │
│                        │ validate  │        │ validate  │                   │
│                        │   .yml    │        │   .yml    │                   │
│                        └─────┬─────┘        └─────┬─────┘                   │
│                              │                    │                          │
│                              ▼                    ▼                          │
│                        ┌───────────┐        ┌───────────┐                   │
│                        │ deploy-   │        │ deploy-   │                   │
│                        │ dev.yml   │        │ prod.yml  │                   │
│                        └─────┬─────┘        └─────┬─────┘                   │
│                              │                    │                          │
└──────────────────────────────┼────────────────────┼──────────────────────────┘
                               │                    │
                               ▼                    ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                           DATABRICKS                                          │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   ┌────────────────────────┐         ┌────────────────────────┐             │
│   │   Catalog: lrtbrabo_dev│         │   Catalog: lrtbrabo_prd│             │
│   │                        │         │                        │             │
│   │  ┌──────────────────┐  │         │  ┌──────────────────┐  │             │
│   │  │ pipeline_sdp_dev │  │         │  │ pipeline_sdp_prd │  │             │
│   │  │ (LSDP Pipeline)  │  │         │  │ (LSDP Pipeline)  │  │             │
│   │  └──────────────────┘  │         │  └──────────────────┘  │             │
│   │                        │         │                        │             │
│   │  ┌──────────────────┐  │         │  ┌──────────────────┐  │             │
│   │  │ [dev] job (PAUSED)│ │         │  │ job (3 AM UTC)   │  │             │
│   │  └──────────────────┘  │         │  └──────────────────┘  │             │
│   │                        │         │                        │             │
│   └────────────────────────┘         └────────────────────────┘             │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Workflow 1: Validação de Pull Requests

Este é o guardião do repositório. Roda em cada PR para `main` ou `dev`:

```yaml
# .github/workflows/validate.yml
name: Validate Bundle

on:
  pull_request:
    branches:
      - main
      - dev
    paths:
      - 'databricks.yml'
      - 'resources/**'
      - 'src/**'
      - '.github/workflows/**'

permissions:
  contents: read
  id-token: write  # Required for workload identity federation

jobs:
  validate-dev:
    name: Validate Dev Target
    runs-on: ubuntu-latest
    environment: dev

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Setup Databricks CLI
        uses: databricks/setup-cli@main

      - name: Validate bundle (dev target)
        run: databricks bundle validate -t dev
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}

  validate-prd:
    name: Validate Production Target
    runs-on: ubuntu-latest
    environment: production

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Setup Databricks CLI
        uses: databricks/setup-cli@main

      - name: Validate bundle (prd target)
        run: databricks bundle validate -t prd
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}
```

### Destaques do Workflow de Validação

**Dois jobs independentes**: `validate-dev` e `validate-prd` rodam em paralelo.

**Paths filter**:
```yaml
paths:
  - 'databricks.yml'
  - 'resources/**'
  - 'src/**'
```
O workflow só roda se arquivos relevantes mudarem. Mudança no README? Não dispara.

**Environments separados**: Cada job usa seu próprio environment (`dev` ou `production`), com suas próprias credenciais.

**A variável mágica**:
```yaml
BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}
```
Essa variável de ambiente sobrescreve `${var.service_principal}` no bundle.

---

## Workflow 2: Deploy para Dev

Dispara automaticamente em cada push para `dev`:

```yaml
# .github/workflows/deploy-dev.yml
name: Deploy to Dev

on:
  push:
    branches:
      - dev
    paths:
      - 'databricks.yml'
      - 'resources/**'
      - 'src/**'
  workflow_dispatch:  # Allow manual trigger

permissions:
  contents: read
  id-token: write

jobs:
  deploy:
    name: Deploy to Dev Environment
    runs-on: ubuntu-latest
    environment: dev

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Setup Databricks CLI
        uses: databricks/setup-cli@main

      - name: Validate bundle
        run: databricks bundle validate -t dev
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}

      - name: Deploy bundle
        run: databricks bundle deploy -t dev --auto-approve
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}

      - name: Display deployment summary
        run: databricks bundle summary -t dev
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}
```

### Destaques do Deploy Dev

**`workflow_dispatch`**: Permite trigger manual pelo GitHub UI — útil para re-deploy sem commit.

**Três etapas em sequência**:
1. `validate` — verifica se o bundle está correto
2. `deploy` — aplica as mudanças
3. `summary` — mostra o que foi criado/atualizado

**`--auto-approve`**: Pula a confirmação interativa (necessário para CI/CD).

---

## Workflow 3: Deploy para Produção

O workflow mais importante — deploy para produção com possibilidade de aprovação:

```yaml
# .github/workflows/deploy-prod.yml
name: Deploy to Production

on:
  push:
    branches:
      - main
    paths:
      - 'databricks.yml'
      - 'resources/**'
      - 'src/**'
  workflow_dispatch:  # Allow manual trigger
    inputs:
      run_job:
        description: 'Run the job after deployment'
        required: false
        default: false
        type: boolean

permissions:
  contents: read
  id-token: write

jobs:
  deploy:
    name: Deploy to Production
    runs-on: ubuntu-latest
    environment: production

    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Setup Databricks CLI
        uses: databricks/setup-cli@main

      - name: Validate bundle
        run: databricks bundle validate -t prd
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}

      - name: Deploy bundle
        run: databricks bundle deploy -t prd --auto-approve
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}

      - name: Display deployment summary
        run: databricks bundle summary -t prd
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}

      - name: Run job (if requested)
        if: ${{ github.event.inputs.run_job == 'true' }}
        run: databricks bundle run pipeline_sdp_job -t prd --no-wait
        env:
          DATABRICKS_HOST: ${{ vars.DATABRICKS_HOST }}
          DATABRICKS_CLIENT_ID: ${{ vars.DATABRICKS_CLIENT_ID }}
          DATABRICKS_CLIENT_SECRET: ${{ secrets.DATABRICKS_CLIENT_SECRET }}
          BUNDLE_VAR_service_principal: ${{ vars.SERVICE_PRINCIPAL_ID }}
```

### Destaques do Deploy Prod

**Input para executar job**:
```yaml
inputs:
  run_job:
    description: 'Run the job after deployment'
    type: boolean
```
Permite escolher se o job roda imediatamente após deploy (útil para primeira execução ou emergências).

**Environment `production`**: GitHub pode exigir aprovação antes de executar jobs neste environment.

**`--no-wait`**: Não bloqueia o workflow esperando o job terminar.

---

## O Bundle: A Peça que Conecta Tudo

O `databricks.yml` define as variáveis que os workflows preenchem:

```yaml
# databricks.yml
bundle:
  name: pipeline_sdp
  databricks_cli_version: ">=0.218.0"

include:
  - resources/*.yml

sync:
  include:
    - src/**/*.py
    - src/**/*.sql

variables:
  environment:
    description: "Environment name (dev, qa, prd)"
  catalog:
    description: "Unity Catalog name"
    default: "lrtbrabo_${var.environment}"
  service_principal:
    description: "Service principal application ID for production run_as"
    default: ""
  schedule_pause_status:
    description: "Job schedule status (PAUSED or UNPAUSED)"
    default: "PAUSED"

targets:
  dev:
    mode: development
    workspace:
      host: https://adb-6313129442315904.4.azuredatabricks.net
      root_path: /Users/${workspace.current_user.userName}/.bundle/${bundle.name}/dev
    run_as:
      service_principal_name: ${var.service_principal}
    variables:
      environment: "dev"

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

### A Conexão Bundle ↔ Workflow

```
GitHub Workflow                    →    Bundle Variable
─────────────────────────────────────────────────────────
BUNDLE_VAR_service_principal       →    ${var.service_principal}
```

O prefixo `BUNDLE_VAR_` é a mágica. Qualquer variável de ambiente com esse prefixo sobrescreve a variável correspondente no bundle.

### Diferenças Entre Targets

| Aspecto | `dev` | `prd` |
|---------|-------|-------|
| **mode** | development | production |
| **Prefixo nos nomes** | `[dev] pipeline_sdp...` | `pipeline_sdp...` |
| **Catalog** | `lrtbrabo_dev` | `lrtbrabo_prd` |
| **Schedule** | `PAUSED` | `UNPAUSED` (3 AM UTC) |
| **Tags** | Nenhuma | `environment: production` |

---

## Configuração de Credenciais

### GitHub Environments

Crie dois environments no GitHub (Settings → Environments):

**Environment: dev**
```
Variables:
  DATABRICKS_HOST: https://adb-6313129442315904.4.azuredatabricks.net
  DATABRICKS_CLIENT_ID: <dev-service-principal-app-id>
  SERVICE_PRINCIPAL_ID: <dev-service-principal-app-id>

Secrets:
  DATABRICKS_CLIENT_SECRET: <dev-service-principal-secret>
```

**Environment: production**
```
Variables:
  DATABRICKS_HOST: https://adb-6313129442315904.4.azuredatabricks.net
  DATABRICKS_CLIENT_ID: <prod-service-principal-app-id>
  SERVICE_PRINCIPAL_ID: <prod-service-principal-app-id>

Secrets:
  DATABRICKS_CLIENT_SECRET: <prod-service-principal-secret>

Protection Rules (opcional):
  Required reviewers: [team-leads]
```

### Por Que Service Principals Separados?

| Ambiente | Service Principal | Permissões |
|----------|-------------------|------------|
| Dev | `sp-databricks-dev` | Catalog `lrtbrabo_dev`, workspace dev |
| Prod | `sp-databricks-prd` | Catalog `lrtbrabo_prd`, workspace prod |

**Princípio do menor privilégio**: SP de dev não consegue destruir recursos de prod.

---

## Autenticação: OAuth M2M

### O Que É OAuth M2M?

Machine-to-Machine authentication usando Service Principals do Azure AD (ou equivalente em outras clouds).

### Variáveis de Ambiente

```bash
# Essas variáveis são lidas pelo Databricks CLI
DATABRICKS_HOST=https://adb-6313129442315904.4.azuredatabricks.net
DATABRICKS_CLIENT_ID=<application-id>
DATABRICKS_CLIENT_SECRET=<client-secret>
```

### Configurando no Databricks

1. Admin Console → Service Principals → Add
2. Adicione o Application ID do SP criado
3. Conceda permissões necessárias (Workspace, Unity Catalog)

---

## Demonstração: O Fluxo Completo

### Passo 1: Developer Cria Feature

```bash
# Nova branch a partir de dev
git checkout dev
git checkout -b feature/add-validation-rule

# Faz mudanças
vim src/bronze/orders.sql  # Adiciona nova validação

# Commit e push
git add .
git commit -m "Add order amount validation"
git push origin feature/add-validation-rule
```

### Passo 2: PR para Dev

```
GitHub:
  → PR: feature/add-validation-rule → dev
  → Workflow validate.yml dispara
  → validate-dev: ✓
  → validate-prd: ✓

Reviewer aprova
PR merged
```

### Passo 3: Deploy para Dev

```
Git push para dev (merge) detectado
  → Workflow deploy-dev.yml dispara

  Step 1: Validate bundle (dev)
    Name: pipeline_sdp
    Target: dev
    Validation OK!

  Step 2: Deploy bundle
    Deploying resources...
    Updated pipeline: pipeline_sdp_dev
    Updated job: [dev] pipeline_sdp_job_dev

  Step 3: Display summary
    Pipeline: pipeline_sdp_dev
    Job: [dev] pipeline_sdp_job_dev (PAUSED)
```

### Passo 4: Teste em Dev

```bash
# Executa o job manualmente para testar
databricks bundle run pipeline_sdp_job -t dev
```

### Passo 5: PR para Main (Produção)

```
GitHub:
  → PR: dev → main
  → Workflow validate.yml dispara
  → validate-dev: ✓
  → validate-prd: ✓

Reviewer aprova
PR merged
```

### Passo 6: Deploy para Produção

```
Git push para main (merge) detectado
  → Workflow deploy-prod.yml dispara

  Step 1: Validate bundle (prd)
    Name: pipeline_sdp
    Target: prd
    Validation OK!

  Step 2: Deploy bundle
    Deploying resources...
    Updated pipeline: pipeline_sdp_prd
    Updated job: pipeline_sdp_job_prd (Schedule: 3 AM UTC, UNPAUSED)

  Step 3: Display summary
    Pipeline: pipeline_sdp_prd
    Job: pipeline_sdp_job_prd
    Tags: environment=production, managed_by=databricks_asset_bundles
```

---

## Rollback: Quando as Coisas Dão Errado

### Cenário: Deploy Quebrou Produção

```bash
# 1. Identifique o commit que funcionava
git log --oneline main

# 2. Reverta o último commit
git revert HEAD

# 3. Push aciona novo deploy
git push origin main

# Workflow deploy-prod.yml executa automaticamente
# Restaura a versão anterior
```

### Rollback Mais Rápido: Re-deploy Manual

No GitHub Actions:
1. Vá para Actions → Deploy to Production
2. Clique em "Run workflow"
3. Selecione o commit anterior no dropdown "Use workflow from"
4. Execute

### Rollback de Dados

Para dados processados pelo LSDP, use Delta Lake time travel:

```sql
-- Ver histórico
DESCRIBE HISTORY lrtbrabo_prd.gold.customer_summary;

-- Restaurar versão anterior
RESTORE TABLE lrtbrabo_prd.gold.customer_summary TO VERSION AS OF 5;
```

---

## Boas Práticas de CI/CD

### 1. Sempre Valide Antes de Deploy

```yaml
- name: Validate bundle
  run: databricks bundle validate -t prd

- name: Deploy bundle
  run: databricks bundle deploy -t prd
```

Se a validação falhar, o deploy nem começa.

### 2. Use Environments para Isolamento

```yaml
jobs:
  deploy:
    environment: production  # Credenciais isoladas
```

### 3. Paths Filter para Eficiência

```yaml
on:
  push:
    paths:
      - 'databricks.yml'
      - 'resources/**'
      - 'src/**'
```

Mudanças em `.md` ou outros arquivos não disparam deploy desnecessário.

### 4. Workflow Dispatch para Emergências

```yaml
on:
  workflow_dispatch:
    inputs:
      run_job:
        type: boolean
```

Permite deploy manual quando necessário (hotfix, reprocessamento).

### 5. Summary para Visibilidade

```yaml
- name: Display deployment summary
  run: databricks bundle summary -t prd
```

Mostra exatamente o que foi deployado — útil para debugging e auditoria.

---

## Checklist de Implementação

### Setup Inicial

- [ ] Criar Service Principals (dev e prd) no Azure AD
- [ ] Adicionar SPs ao Databricks Workspace
- [ ] Configurar permissões nos Unity Catalogs
- [ ] Criar GitHub Environments (dev, production)
- [ ] Configurar variables e secrets em cada environment
- [ ] Configurar protection rules para production (opcional)

### Workflows

- [ ] Criar `.github/workflows/validate.yml`
- [ ] Criar `.github/workflows/deploy-dev.yml`
- [ ] Criar `.github/workflows/deploy-prod.yml`
- [ ] Testar cada workflow com push de teste

### Testes de Validação

- [ ] Push para dev → deploy funciona
- [ ] PR para main → validação executa (dev e prd)
- [ ] Merge para main → deploy prod funciona
- [ ] workflow_dispatch funciona
- [ ] Rollback funciona (git revert + push)

---

## O Resultado Final

Depois de implementar tudo, você tem:

```
┌─────────────────────────────────────────────────────────────────┐
│                    O QUE VOCÊ CONQUISTOU                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ✓ Código versionado        - Tudo no Git, nada manual         │
│  ✓ Ambientes isolados       - Dev ≠ Prod, SPs diferentes       │
│  ✓ Deploy automatizado      - Zero cliques no console          │
│  ✓ Validação em PRs         - Erros detectados antes do merge  │
│  ✓ Schedule diferenciado    - Pausado em dev, ativo em prod    │
│  ✓ Rollback simples         - git revert e push                │
│  ✓ Auditoria completa       - Quem, quando, o quê              │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

Isso não é mais um "projeto de dados". É uma **operação de dados profissional**.

---

## Recapitulando a Série

| Parte | Tema | O Que Aprendemos |
|-------|------|------------------|
| **0** | Fundação | Git é a fonte da verdade; deploy imutável |
| **1** | Bundles | `databricks.yml` como núcleo; targets multi-ambiente |
| **2** | LSDP | Pipelines declarativos; CDC; medallion architecture |
| **3** | CI/CD | GitHub Actions; automação end-to-end |

### A Mensagem Final

Operações de dados modernas não são sobre ferramentas específicas. São sobre **princípios**:

- **Versionamento** de tudo (código, configuração, infraestrutura)
- **Automação** de tudo (validação, deploy, rollback)
- **Isolamento** de ambientes (dev, qa, prod)
- **Governança** incorporada (aprovações, auditoria)

Databricks Bundles, LSDP e GitHub Actions são implementações desses princípios. Amanhã podem surgir novas ferramentas. Mas os princípios permanecem.

---

## Recursos Adicionais

- [Databricks Asset Bundles Documentation](https://docs.databricks.com/dev-tools/bundles/)
- [LSDP (Lakeflow Declarative Pipelines) Documentation](https://docs.databricks.com/delta-live-tables/)
- [GitHub Actions for Databricks](https://github.com/databricks/setup-cli)
- [Repositório do projeto](https://github.com/lrtbrabo/databricks-cicd-sample)

---

*Obrigado por acompanhar esta série! Se este conteúdo foi útil, compartilhe com outros engenheiros de dados. Juntos, elevamos o nível da comunidade.*

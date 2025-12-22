# A Fundação Moderna de Data & AI: Por Que a Forma de Operar Dados Precisa Mudar

*Antes de falar de ferramentas, pipelines ou automação — entenda a mudança de mentalidade que separa operações amadoras de operações profissionais*

---

## O Cenário Que Você Provavelmente Conhece

Era segunda-feira, 8h47 da manhã. O Slack explodiu:

> **@canal-dados** O dashboard de vendas está desatualizado desde sexta!
>
> **Ana (BI):** O pipeline não rodou no fim de semana?
>
> **Bruno (Dados):** Deixa eu ver... qual pipeline mesmo?
>
> **Ana:** O que alimenta o dashboard_vendas_v2
>
> **Bruno:** Temos pipeline_vendas, pipeline_vendas_novo, vendas_etl_v3...
>
> **Ana:** O que o Carlos configurou antes de sair de férias
>
> **Bruno:** ...ele não documentou nada?

Resultado: 2 horas para descobrir qual job era o correto. Mais 1 hora para entender por que tinha parado. E a descoberta final? Alguém tinha "ajustado" o cluster de produção na sexta-feira "só pra testar uma coisa" e esqueceu de voltar.

**Se essa história parece familiar, este artigo é para você.**

---

## A Engenharia de Dados Ficou Para Trás

Pare e pense: como times de software operam hoje?

- Infraestrutura? Código no Git (Terraform, Kubernetes).
- Deploys? Automatizados em minutos (GitHub Actions, GitLab CI).
- Configurações? Arquivos versionados, revisados, auditáveis.
- Rollback? Um comando.

Agora pense em como a maioria dos times de dados ainda opera:

- Jobs? Criados clicando em interfaces.
- Configurações? "Documentadas" em Confluence (que ninguém atualiza).
- Deploy? Manual, copiando notebooks entre workspaces.
- Rollback? "Tenta lembrar como era antes".

**Isso não é engenharia. É improvisação.**

A boa notícia? O ecossistema de dados finalmente está evoluindo. E quem entender essa mudança agora vai estar muito à frente.

---

## A Grande Virada: Do Imperativo ao Declarativo

A mudança mais importante não é sobre ferramentas. É sobre como você pensa.

### O Modelo Imperativo (Como Ainda Fazemos)

Você diz **como** fazer:

*"Vá ao console. Clique aqui. Configure assim. Depois clique ali. Salve. Execute."*

Cada passo é uma ação manual. Se errar um clique, boa sorte descobrindo onde. Se precisar replicar em outro ambiente? Refaz tudo. Se alguém perguntar "o que mudou desde ontem"? Silêncio constrangedor.

### O Modelo Declarativo (Para Onde Estamos Indo)

Você declara **o que** quer:

*"Quero um job que rode às 3h da manhã, processe dados do bronze ao gold, e me notifique se falhar."*

A ferramenta descobre como criar, atualizar ou remover recursos para chegar no estado desejado. Quer mudar o horário? Edita uma linha. Quer replicar em outro ambiente? O mesmo arquivo funciona. Quer saber o que mudou? `git diff`.

### Por Que Isso Importa

| Pergunta | Imperativo | Declarativo |
|----------|------------|-------------|
| "Quem criou esse job?" | 🤷 | `git blame` |
| "O que mudou desde a última versão?" | 🤷 | `git diff` |
| "Como replico isso em outro ambiente?" | "Anota aí..." | Mesmo arquivo |
| "Como volto para a versão anterior?" | "Boa sorte" | `git revert` |

---

## O Princípio Fundamental

Aqui está a mudança de mentalidade que conecta tudo:

> **Se não está no Git, não existe em produção.**

Parece radical? É radical. E é exatamente o que separa operações amadoras de operações profissionais.

Isso significa:
- **Código** no Git
- **Configuração** no Git
- **Infraestrutura** no Git
- **Mudanças** revisadas no Git
- **Deploys** automatizados a partir do Git

Nenhum clique manual em produção. Nenhuma configuração "que só o Carlos sabe". Nenhum "ajuste rápido" que ninguém documenta.

---

## Os Pilares da Operação Moderna

Se eu tivesse que resumir a evolução em quatro pilares, seriam estes:

### 1. Versionamento Total

Não apenas código, mas tudo que define o sistema:
- Pipelines
- Jobs e schedules
- Configurações de ambiente
- Permissões
- Workflows de automação

Tudo no repositório. Auditável. Rastreável. Reversível.

### 2. Ambientes Isolados

Dev é dev. QA é QA. Prod é prod. Nunca mais "funcionou no meu notebook":

- **Desenvolvimento**: onde você experimenta, com schedule pausado
- **QA**: onde você valida qualidade de dados antes de produção
- **Produção**: isolado, automatizado, com governança

O mesmo código se comporta diferentemente por ambiente — sem duplicação, sem inconsistência.

### 3. Deploy Automatizado com Quality Gates

Humanos não fazem deploy. Humanos fazem commit.

```
Mudança no código
    ↓
Commit no Git
    ↓
Automação valida
    ↓
Deploy para Dev
    ↓
Deploy para QA + Testes de Qualidade
    ↓
Testes passaram? → Deploy para Prod
```

Sem "conecta no Databricks". Sem "clica aqui e ali". Sem surpresas. E com a garantia de que dados ruins não chegam em produção.

### 4. Rollback Trivial

Quando algo dá errado (e vai dar), a pergunta é: quanto tempo leva para voltar?

- Operação legada: horas, se tiver sorte
- Operação moderna: minutos — literalmente `git revert && git push`

---

## O Custo de Não Evoluir

Vou ser direto. Se sua operação de dados ainda funciona assim:

- Jobs criados manualmente no console
- "Funciona no meu notebook" como critério de deploy
- Ninguém sabe exatamente o que está rodando em produção
- Medo de fazer mudanças porque "pode quebrar"
- Onboarding de novos membros leva semanas

...você não está apenas atrasado. Você está acumulando dívida técnica que vai cobrar juros compostos.

A pergunta não é "se" vai precisar mudar. É "quando" — e quanto vai custar ter esperado.

---

## O Ecossistema Está Pronto

O que mudou nos últimos anos é que as ferramentas finalmente amadureceram.

Hoje é possível:
- Definir pipelines de dados de forma declarativa
- Versionar absolutamente tudo
- Automatizar deploy de ponta a ponta
- Ter ambientes isolados de verdade (dev, qa, prod)
- Integrar testes de qualidade de dados no CI/CD
- Fazer rollback em segundos

Não é mais "teoria de conferência". É realidade em produção.

---

## O Que Vem Por Aí: A Jornada Completa

Este artigo estabeleceu o **porquê**. Mas conceitos sem implementação são apenas boas intenções.

Nos próximos artigos, vamos construir juntos uma operação de dados moderna do zero ao deploy em produção. Não com exemplos genéricos — com um projeto real.

### Parte 1: A Linguagem do Deploy Moderno

Vamos abrir o `databricks.yml` e entender como **Databricks Asset Bundles** funcionam:
- Como estruturar um projeto
- Como definir jobs e pipelines como código
- Como configurar múltiplos ambientes (dev, qa, prod)
- Como variáveis tornam tudo flexível

### Parte 2: Pipelines de Dados Declarativos

Vamos escrever um pipeline completo usando **LSDP** (Lakeflow Spark Declarative Pipelines):
- Arquitetura Medallion (Bronze → Silver → Gold)
- Change Data Capture (CDC) sem código complexo
- Validação de dados nativa
- Como tudo se integra ao bundle

### Parte 3: CI/CD com Quality Gates

Vamos conectar tudo com **GitHub Actions** e **DQX** (Databricks Labs Data Quality):
- Validação automática em Pull Requests
- Deploy para dev a cada commit
- Ambiente de QA com testes de qualidade automatizados
- Deploy para prod somente após quality gates passarem
- Rollback quando algo der errado

Ao final da série, você terá um projeto funcionando — com três ambientes, testes de qualidade integrados e CI/CD completo — que pode clonar e adaptar para sua realidade.

---

## Conclusão: A Base Antes da Construção

Antes de mergulhar em YAML, SQL e workflows, você precisava entender o **porquê**.

Operações de dados modernas não são sobre ferramentas específicas. São sobre princípios:

- **Git é a fonte da verdade**
- **Código declara intenção**
- **Deploys são automatizados**
- **Ambientes são isolados**

Esses princípios existiam no mundo de software há anos. Agora é a vez dos dados.

Se sua operação ainda depende de cliques manuais e conhecimento na cabeça das pessoas, o momento de mudar é agora.

---

**No próximo artigo**, vamos começar a transformar esses conceitos em código. Abriremos o projeto, entenderemos a estrutura, e você vai ver como um bundle funciona de verdade.

---

*Este é o primeiro artigo de uma série de 4 sobre operações modernas de dados no Lakehouse. Siga para acompanhar a jornada completa!*

**Repositório do projeto:** [github.com/lrtbrabo/databricks-cicd-sample](https://github.com/lrtbrabo/databricks-cicd-sample)

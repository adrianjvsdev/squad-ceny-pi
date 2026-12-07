# Alterações de 06/12/2026

Registro do que foi feito nesta sessão e do que dá para fazer depois.

> **Estado do Git:** nada foi commitado. Tudo está no working tree da `main`. O próximo passo é criar uma branch (ex.: `feat/previsao-risco-ml`) e abrir um PR.

---

## 1. Ambiente e banco de dados

### `frontend/.env.local` não é mais necessário
- O front não lê nenhuma variável de ambiente. O endereço da API está fixo em [frontend/lib/api.js](frontend/lib/api.js) (`http://localhost:8000`).
- As duas variáveis antigas foram removidas do código em commits anteriores: `NEXT_PUBLIC_API_URL` e `NEXT_PUBLIC_MOCK_DIAGNOSTICO`.
- A chave do Gemini fica só no backend, em `GEMINI_API_KEY` no `backend/.env`.
- Um `frontend/.env.local` vazio pode ser apagado sem problema.

### Auditoria do PostgreSQL (banco `ceny`)
Depois da migração do SQLite para o Postgres, conferi o banco somente com leitura. Ele está limpo:
- as 30 tabelas do banco são exatamente as 30 que os models esperam;
- não há tabelas antigas, migrations órfãs nem ContentTypes de models que não existem mais.

### Dados inseridos
As empresas que já existiam ("google" e "WhatsApp 2") não foram alteradas.

| Empresa | Comando | Login (senha `123456`) | Conteúdo |
|---|---|---|---|
| USPE Industria (id 3) | `seed_mock_data --with-os --with-planos` | `mariafernanda@uspe.com` (admin), `gestor@`, `tecnico@`, `carlosulberg@uspe.com` | 5 equipamentos, 21 OS, 7 planos. Fica no **modo coleta** do ML |
| Indústria Exemplo [SINTÉTICO] (id 4) | `gerar_historico_sintetico` | `admin@sintetico.example` (também `operador@`, `tecnico1@`, `tecnico2@` e `tecnico3@`) | 30 equipamentos, 723 OS, 30 planos, 217 anomalias IoT (2 anos) |

O modelo de risco foi treinado com `treinar_modelo_risco` e salvo em `backend/modelos_risco/empresa_4.joblib`. A regressão logística foi a escolhida (ROC-AUC 0,706), com os mesmos números da sessão de 28/11.

---

## 2. Relatórios: custo de manutenção removido

O sistema não registra custo, então os indicadores de custo não tinham como ser calculados. Ficaram só os indicadores que o sistema consegue medir:
- **Confiabilidade:** MTBF, MTTF, MTTR e Disponibilidade, sem mudança.
- **Gestão:** aderência ao plano preventivo, manutenção planejada e backlog de OS.

O que saiu:
- o cartão "Custo de manutenção";
- o gráfico "Custo por tipo de manutenção";
- a coluna "Custo" da tabela por equipamento e do CSV exportado;
- o cálculo de custo e a função `formatarMoeda`, em [frontend/lib/confiabilidade.js](frontend/lib/confiabilidade.js).

Ajustes de layout:
- a seção de gestão usa a grade nova `.ceny-grid-3` (3 cartões, que viram 1 coluna em tela estreita);
- "OS por tipo" ocupa a largura toda;
- "Equipamentos com mais falhas" e "Falhas por tipo de problema" ficam lado a lado.

---

## 3. Campo `custo` removido do backend

Nenhum formulário preenchia esse campo e nenhuma tela o lia mais.

- Ele saiu do `OrdemServico` ([backend/ordens_servico/models.py](backend/ordens_servico/models.py)), do serializer e da lista de campos dos testes.
- Migration criada: `ordens_servico/migrations/0008_remove_ordemservico_custo.py`.
- **⚠️ Ainda não foi aplicada no Postgres.** Para aplicar:
  ```bash
  cd backend
  venv\Scripts\activate
  python manage.py migrate
  ```
  Isso apaga a coluna `custo` e não dá para desfazer. Antes de aplicar, nada quebra: a coluna aceita nulo e o Django só deixou de usá-la.
- **Gerador sintético ([backend/risco/sintetico.py](backend/risco/sintetico.py)):** ele sorteava o custo com o mesmo gerador aleatório que decide as falhas.
  - Tirar esses sorteios mudou o histórico da seed 42, e o teste `test_redescobre_os_padroes_plantados` falhou (a importância da preventiva caiu de 0,072 para 0,013).
  - A solução foi `_manter_sequencia(rng)`: um sorteio descartado no lugar de cada custo antigo.
  - Conferido: a seed 42 gera exatamente as mesmas 723 OS que estão no banco.

---

## 4. Machine Learning, Fase 3: previsão de risco na tela

### Backend
- **Endpoint `GET /api/risco/previsoes/`** ([backend/risco/views.py](backend/risco/views.py) e [urls.py](backend/risco/urls.py)), aberto para qualquer usuário autenticado.
  - O modelo é da empresa toda, mas a lista só traz os equipamentos visíveis ao usuário (`Equipamento.objects.visiveis_para`).
  - `estado: "ativo"`: devolve o cartão do modelo e o ranking.
  - `estado: "coleta"`: devolve o progresso (falhas e dias).
  - Usuário sem empresa recebe 404.
- **[backend/risco/previsoes.py](backend/risco/previsoes.py)** monta a resposta:
  - **Nível** baixo, médio ou alto, relativo à taxa média de falha da empresa. Alto é pelo menos 1,5× essa taxa, e baixo, menos de 0,5×. A tela mostra níveis, e não porcentagens, porque o modelo exagera nas pontas.
  - **Fator principal:** para cada grupo de features, quanto o risco cairia se aquele grupo estivesse na média da frota. Vale para os três algoritmos candidatos. Vem com um detalhe concreto, por exemplo "3 preventivas não feitas em 180 dias" ou "Bomba costuma falhar mais que a média".
  - **Cartão do modelo:** algoritmo, data do treino, métricas comparadas à referência, importâncias e `dados_sinteticos` (verdadeiro quando o CNPJ é o da empresa sintética).
- **Testes:** 8 novos em [backend/risco/test_api.py](backend/risco/test_api.py). A suíte inteira tem **544 testes, todos passando**.

### Frontend
- [RelatoriosML.js](frontend/app/components/dashboard/relatorios/RelatoriosML.js) foi reescrito. Agora tem:
  - o ranking "Maior risco nos próximos 30 dias", com filtro por nível e "Ver todos";
  - o cartão do modelo;
  - os selos "Modelo ativo" ou "Modo coleta" e "Treinado com dados sintéticos";
  - a tela do modo coleta, com barras de progresso.
- Cliente da API em [frontend/lib/risco.js](frontend/lib/risco.js).
- O filtro de **setor** da página vale para o ranking. O de **período** não vale, porque o modelo usa o histórico inteiro, e a tela diz isso.
- O que saiu:
  - os 3 cartões "em breve" (RUL, anomalias e causa raiz), que não dá para fazer com os dados atuais;
  - o seletor "Base de análise", que usava uma regra de 5 falhas diferente da regra real (30 falhas e 180 dias);
  - `historicoParaML` e `MIN_FALHAS_TREINO`.

---

## 5. Documentação e limpeza
- **README:**
  - app `risco/` e pasta `modelos_risco/` na estrutura do projeto;
  - comandos `gerar_historico_sintetico` e `treinar_modelo_risco`;
  - variável `RISCO_MODELOS_DIR`;
  - seção do endpoint, com um resumo de como o modelo funciona;
  - scikit-learn nas tecnologias;
  - padrão de `GEMINI_TIMEOUT_SECONDS` corrigido para **30**, que é o valor do `settings.py`.
- **`backend/requirements.txt`:** convertido de UTF-16 para UTF-8, com o mesmo conteúdo. O `pip` lê o arquivo sem erro. Não use `pip freeze > requirements.txt` no PowerShell 5.1, porque ele grava em UTF-16 de novo.
- **`alteracoes.md` antigo (28/11):** foi apagado e substituído por este arquivo. O conteúdo continua no histórico do git, no commit `41f90c0`.

---

## 6. Próximos passos

### Imediatos
1. Rodar `python manage.py migrate` para aplicar a remoção do `custo`.
2. Criar a branch, commitar e abrir o PR.
3. Colocar a `GEMINI_API_KEY` no `backend/.env` para a triagem e os diagnósticos por IA.

### Machine Learning
- **Retreino automático:** uma task semanal no Celery Beat chamando `treino.treinar` para cada empresa com histórico suficiente. Hoje o retreino é manual.
- **Aviso de modelo desatualizado:** mostrar um selo quando `treinado_em` passar de N dias ou quando houver equipamentos cadastrados depois do treino.
- **Porcentagens confiáveis:** calibrar o modelo (`CalibratedClassifierCV`, isotônica ou Platt) para poder mostrar a probabilidade em vez de só o nível.
- **Robustez do teste de padrões:** `test_redescobre_os_padroes_plantados` depende da seed 42 (ficou claro hoje). Rodar com 3 a 5 seeds e conferir a média deixa o teste mais honesto.
- **Limitação conhecida:** o grupo "histórico de falhas" tem importância negativa. Regularizar mais pode resolver, mas escolher esse ajuste exige validação aninhada.
- **Novas features:** cumprimento das preventivas pelo `ExecucaoPlano` e tipo de problema das falhas anteriores (triagem por IA).
- **Análises que saíram da tela:** RUL e detecção de anomalias só são possíveis se o IoT passar a **guardar as leituras**, porque hoje só guarda as anomalias. Causa raiz recorrente poderia começar agrupando o `tipo_problema` da triagem.

### Relatórios
- Mover os cálculos de MTBF, MTTF, MTTR e Disponibilidade do front para o backend, com testes em Python e uma regra única.
- Exportar o ranking de risco em CSV.
- Clicar num equipamento do ranking para abrir o detalhe dele ou agendar uma preventiva.

### Produto
- Custo e horas reais na conclusão da OS **só se** o processo da empresa passar a registrar esses dados. Nesse caso, o campo volta junto com o formulário que o preenche, nunca solto como antes.

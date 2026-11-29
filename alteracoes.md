# Alterações de 28/11/2026

Registro de tudo o que foi feito nesta sessão, para retomar o trabalho (inclusive numa nova sessão do Claude Code) com contexto.

> **Estado do Git: nada foi commitado.** Tudo abaixo está só no working tree da branch `refactor/design-patterns`. O dono do projeto pediu explicitamente para não commitar ainda.

---

## 1. Frontend copiado de outro projeto (sem merge)

**Situação:** o frontend de outro projeto (um redesign deste mesmo código) foi copiado por cima da pasta `frontend/`, sem passar por branch ou PR.

**Diagnóstico feito:**
- Não existe "merge" a fazer: para o Git são apenas arquivos alterados e não commitados.
- Só **28 arquivos mudaram de conteúdo**. Os outros ~19 que aparecem como `M` (os `lib/*.js`, `package.json`, `package-lock.json`, `next.config.mjs`...) diferem **só na quebra de linha** (LF x CRLF). Para conferir: `git diff --ignore-cr-at-eol --stat`.
- As mudanças nos componentes existentes são **visuais** (bordas, sombras, fontes). A lógica de IA, Preventivas e Chamados foi preservada.
- **Arquivos novos** que vieram com o front: `app/components/brand/CenyLogo.js`, `app/components/dashboard/pages/RelatoriosPage.js`, `app/components/dashboard/relatorios/` (`Graficos.js`, `Painel.js`, `RelatoriosML.js`, `TabelaConfiabilidade.js`) e `lib/confiabilidade.js`.
- As dependências do `package.json` não mudaram (não precisa de `npm install` se o `node_modules` já existir). O `eslint` passou sem erros.

**Pendências dessa parte (não resolvidas, decisão do dono):**
- `backend/config/settings.py`: o front copiado trouxe junto `GEMINI_MODEL` de `gemini-3.8-flash` → `gemini-2.5-flash` e `GEMINI_TIMEOUT_SECONDS` de `10` → `30`. **Não foi confirmado se a troca foi intencional.** Para desfazer só esse trecho, edite as duas linhas à mão (não use `git checkout` no arquivo inteiro, porque ele também tem as mudanças do app `risco` descritas abaixo).
- `README.md` foi reescrito pelo front copiado (seções reorganizadas, Testes e Comandos úteis novos). Falta conferir se nada documentado pelo time sumiu.
- Recomendação dada: criar uma branch própria (ex.: `feat/novo-frontend`), descartar os arquivos que só mudaram a quebra de linha e abrir um PR para a `main`.

---

## 2. Bug corrigido: cadastro de empresa dava 401 na primeira tentativa

**Sintoma:** ao cadastrar uma empresa nova, a primeira tentativa falhava (`POST /api/registro/ 401` seguido de `POST /api/token/refresh/ 401`) e a segunda funcionava.

**Causa:** um token antigo ficava salvo no `localStorage`. O interceptor do axios ([frontend/lib/api.js](frontend/lib/api.js)) anexava esse token em **toda** requisição, inclusive no registro. O DRF valida o token **antes** de checar o `AllowAny` e devolvia 401. O front tentava renovar com o refresh, que também era velho, falhava e apagava os tokens. Por isso a segunda tentativa, sem token, funcionava.

**Correção:**
- [backend/usuarios/views.py](backend/usuarios/views.py): `RegistroView` com `authentication_classes = []`.
- [frontend/lib/api.js](frontend/lib/api.js): constante `ROTAS_PUBLICAS = ["/api/token/", "/api/registro/"]`. Essas rotas não recebem o token e um 401 nelas não dispara o refresh. Efeito colateral bom: senha errada no login agora mostra a mensagem de erro em vez de recarregar a página.
- [backend/usuarios/tests.py](backend/usuarios/tests.py): teste `test_token_invalido_no_header_nao_bloqueia_registro`. Ele falha sem a correção (`401 != 201`) e passa com ela.

---

## 3. Análise: padrões de projeto (GoF) na aba de Relatórios

O projeto já tem 3 padrões bem justificados:
- **Observer:** `LogAuditoria` observa `OrdemServico` e `PlanoManutencao` (`notificacoes/signals.py`).
- **Facade:** `OrdemServicoService`.
- **Strategy:** as duas chamadas de IA (triagem e diagnóstico).

**Conclusão:** **não** criar um padrão GoF novo para os Relatórios. Seria overengineering, porque a aba só busca dados, aplica fórmulas fixas e exibe.

**Descoberta:** a aba de Relatórios **já estava conectada** ao backend. Ela busca `/api/ordens-servico/` e `/api/equipamentos/` e calcula MTBF, MTTR, disponibilidade etc. **no front** ([frontend/lib/confiabilidade.js](frontend/lib/confiabilidade.js)). A aderência das preventivas já vem do backend (`manutencao/indicadores.py`). Só a seção de ML era uma vitrine sem backend.

**Ideia registrada (não feita):** mover os cálculos de confiabilidade para o backend, num lugar único de regra e com testes em Python, sem criar padrão novo. Um Strategy só faria sentido no ML quando houver 2 ou mais modelos de verdade. A referência simples e o modelo de ML já têm a mesma interface, o que é um Strategy "natural" caso alguém pergunte.

---

## 4. Machine Learning: previsão de risco de falha (scikit-learn)

### Decisões tomadas com o dono do projeto
- **Objetivo:** aprender a fazer um bom ML de previsão de falhas, mesmo com dados fictícios. Não é um modelo para uma empresa real.
- **Escopo:** **um modelo só**, a probabilidade de cada equipamento ter uma falha nos próximos **30 dias**. Falha = OS **corretiva** não cancelada. Os outros 3 cards da vitrine (RUL, anomalias, causa raiz) não serão implementados agora. **Não dá para fazer RUL nem detecção de anomalias honestamente**, porque o IoT ([manutencao/iot_Mock.py](backend/manutencao/iot_Mock.py)) sorteia valores uniformes e não guarda as leituras, só as anomalias.
- **Um modelo por empresa** (não global). Empresa sem histórico entra em **"modo coleta"**: os dados começam a contar a partir de agora. Empresa com histórico já pode treinar. A empresa sintética representa esse segundo caso.
- Uma seção 7 de [docs/prompts/meta-prompt-agendamento-e-previsao-risco.md](docs/prompts/meta-prompt-agendamento-e-previsao-risco.md) já planejava uma previsão de risco em 3 camadas. Aproveitamos as boas práticas da "Camada 2" (dataset point-in-time, validação temporal) e cortamos o resto (modelo bayesiano, Gemini explicando, redesign do Mapa de Risco).

### Dependências instaladas (pelo dono, no venv do backend)
`scikit-learn==1.9.1`, `numpy==2.5.5`, `scipy==1.18.1`, `joblib==1.6.0`, `threadpoolctl==3.8.0`, `cloudpickle==3.1.3` (dependência do joblib) e `narwhals==2.29.0` (dependência do scikit-learn), já adicionadas ao `backend/requirements.txt`.

> ⚠️ O `backend/requirements.txt` está em **UTF-16** (provavelmente de um `pip freeze >` no PowerShell 5.1). Não rode `pip freeze > requirements.txt` no PowerShell, use o Git Bash ou edite à mão.

O venv usa **Python 3.14**.

### App novo: `backend/risco/`

Registrado em `INSTALLED_APPS` ([backend/config/settings.py](backend/config/settings.py)). Não tem models nem migrations.

| Arquivo | O que faz |
|---|---|
| [risco/sintetico.py](backend/risco/sintetico.py) | Gerador de histórico sintético: simulação pura (sem banco), gravação (`persistir`) e `limpar()` |
| [risco/dataset.py](backend/risco/dataset.py) | Dataset "point-in-time": uma linha por equipamento por semana, features só com o passado |
| [risco/treino.py](backend/risco/treino.py) | Treino, avaliação, importância, salvamento e `prever()` |
| [risco/management/commands/gerar_historico_sintetico.py](backend/risco/management/commands/gerar_historico_sintetico.py) | Comando do gerador |
| [risco/management/commands/treinar_modelo_risco.py](backend/risco/management/commands/treinar_modelo_risco.py) | Comando de treino que imprime o relatório |
| [risco/tests.py](backend/risco/tests.py) | 20 testes do gerador |
| [risco/test_modelo.py](backend/risco/test_modelo.py) | 14 testes do dataset e do modelo |

Outras alterações ligadas ao ML:
- `settings.py`: `RISCO_MODELOS_DIR` (padrão `backend/modelos_risco/`, configurável por variável de ambiente).
- `.gitignore`: `backend/modelos_risco/` (o modelo treinado não vai para o Git).

### Gerador de dados sintéticos (Fase 1)

Cria uma **empresa separada**, "Indústria Exemplo [SINTÉTICO]" (CNPJ `99.999.999/0001-99`), e simula **dia a dia** um histórico de operação.

**Regras plantadas** (o "sinal" que o modelo precisa redescobrir), em `risco_diario()`:
- cada tipo de equipamento tem uma taxa base de falha e uma sensibilidade à preventiva atrasada;
- o risco cai logo após a preventiva e dispara quando ela passa do prazo;
- reincidência: falha nos últimos 21 dias multiplica o risco por 1,7;
- idade: +4% de risco por ano de operação;
- em equipamentos com IoT, 60% das falhas são precedidas por 1 a 3 anomalias; há também alarmes falsos.

Cada equipamento recebe uma **disciplina** de preventiva, que existe só na simulação: **boa** (atraso de 0 a 2 dias), **média** (0 a 10 dias, 10% não feitas) ou **ruim** (5 a 30 dias, 35% não feitas).

**Decisões de implementação:**
- **Preventiva "não feita" = OS preventiva gerada e CANCELADA**, não `ExecucaoPlano` pulada. Pulada com motivo `manual` não conta na aderência da aba Preventivas, e cancelada conta como não cumprida.
- O marcador `[SINTÉTICO]` fica na **descrição** das OS e no nome da empresa, não no título.
- Metade das corretivas ganhou uma `TriagemIA` com `modelo_usado="historico-sintetico"`, para o gráfico de falhas por tipo de problema nos Relatórios não ficar vazio.
- A gravação usa `bulk_create`, que **não dispara os signals**: nenhum `LogAuditoria` nem notificação. O `limpar()` desliga os receivers do Observer enquanto apaga (`sem_auditoria()`).
- `data_abertura` (e `detectada_em`, `criado_em`, `data_cadastro`) é `auto_now_add`, por isso a data simulada é aplicada com `bulk_update` depois do `bulk_create`.
- `Equipamento` e `Usuario` usam `SET_NULL` para setor e empresa, então o `limpar()` apaga os dois explicitamente.
- O comando recusa rodar com `DEBUG=False`, a menos que venha `--force`.
- Padrão de **730 dias** (2 anos). Com 1 ano, a avaliação do modelo variava demais de uma seed para outra.

### Dados inseridos no banco local (`backend/db.sqlite3`)

Gerados com `python manage.py gerar_historico_sintetico` (730 dias, seed 42):

- **Empresa id 3:** "Indústria Exemplo [SINTÉTICO]". A empresa id 1 ("Ceninhas") já existia e não foi tocada.
- **Usuários** (senha `123456`): `admin@sintetico.example`, `operador@sintetico.example`, `tecnico1@sintetico.example`, `tecnico2@sintetico.example` e `tecnico3@sintetico.example`.
- **4 setores:** Utilidades, Produção, Embalagem e Logística. Técnico 1 atende Utilidades e Produção, técnico 2 Produção e Embalagem, técnico 3 Embalagem, Logística e Utilidades. O operador fica em Produção e Embalagem.
- **6 tipos:** Compressor, Caldeira, Bomba, Esteira, Motor elétrico e Empilhadeira.
- **30 equipamentos** (tags `SINT-<SIGLA>-NN`, ex.: `SINT-BMB-02`), 14 com IoT. Disciplina: 15 boa, 5 média e 10 ruim.
- **30 planos preventivos**, um por equipamento.
- **723 OS:** 232 corretivas (222 falhas reais e 10 alarmes falsos cancelados), 464 preventivas e 27 preditivas.
- **217 anomalias IoT.**
- A aderência às preventivas ficou em torno de 58% nos últimos 90 dias. Isso é esperado, por causa dos equipamentos com disciplina ruim.
- O banco foi de ~390 KB para ~850 KB. O volume é irrelevante tanto para SQLite quanto para Postgres gratuito.
- **Modelo treinado salvo** em `backend/modelos_risco/empresa_3.joblib` (com o relatório em `empresa_3.json`).

### Modelo (Fase 2)

**Dataset ([risco/dataset.py](backend/risco/dataset.py)):** um corte por semana, depois de 90 dias de aquecimento e até `hoje - 30 dias` (o rótulo precisa estar completamente observado). As features usam só eventos anteriores ao corte:
`dias_desde_preventiva`, `atraso_preventiva_dias`, `preventivas_nao_feitas_180d`, `falhas_30d`, `falhas_90d`, `falhas_180d`, `dias_desde_ultima_falha`, `anomalias_7d`, `anomalias_30d`, `tem_iot`, `idade_anos` e o one-hot do tipo. O rótulo é 1 se houve falha em `[corte, corte + 30 dias)`.

**Treino ([risco/treino.py](backend/risco/treino.py)):**
- 3 candidatos: **referência** (regressão logística só com `falhas_180d`), **regressão logística** (com `StandardScaler`) e **Random Forest** (300 árvores, `min_samples_leaf=5`).
- **Validação walk-forward:** a metade mais recente dos cortes vira 4 janelas de teste, cada uma treinada só com o que veio antes, com **embargo de 30 dias**.
- **Escolha pelo menor Brier médio**, critério definido antes de ver os resultados. Se a referência ganhar, ela é escolhida e o relatório diz isso.
- Métricas: ROC-AUC, PR-AUC, Brier e acerto no top 5 por semana, mais a tabela de calibração.
- **Importância por permutação de GRUPOS** (preventiva, histórico de falhas, anomalias IoT, idade e tipo), na média das janelas.
- O modelo escolhido é retreinado com todo o histórico e salvo com `joblib`.
- **Modo coleta:** abaixo de **30 falhas** ou **180 dias** de histórico, levanta `DadosInsuficientes` com o progresso.

**Resultado atual (empresa sintética):**
```
Modelo                              ROC-AUC  PR-AUC   Brier  Top 5
Referência (falhas em 180 dias)       0.695   0.402  0.1632    45%
Regressão logística                   0.706   0.465  0.1597    45%  <- escolhido
Random Forest                         0.692   0.402  0.1702    39%

Importância (queda do ROC-AUC ao embaralhar o grupo):
  Tipo de equipamento                  +0.155
  Preventivas (atraso e não feitas)    +0.072
  Anomalias IoT                        +0.024
  Idade do equipamento                 -0.004
  Histórico de falhas                  -0.021
```
- **Teto ("oráculo" que conhece a fórmula da simulação): ROC-AUC ≈ 0,70.** O modelo está praticamente no máximo possível. O resto é aleatoriedade.
- Calibração: o modelo é "confiante demais" nas pontas (quando prevê 60%, falham ~46%; quando prevê 4%, falham ~8%). **Recomendação para a tela: mostrar níveis (baixo, médio, alto) e o ranking, não porcentagens exatas.**
- A empresa Ceninhas (id 1) fica em modo coleta: "0 de 30 falhas, 0 de 180 dias".

**Lições registradas (úteis para a apresentação):**
1. Avaliar numa janela só engana. Com a seed 42, o último trimestre foi calmo e a referência "ganhou". O walk-forward resolveu isso sem trocar o critério de escolha.
2. A importância de features correlacionadas engana. O atraso da preventiva aparecia com importância zero, mas nos dados a taxa de falha dobra com mais de 15 dias de atraso (42% contra 20%). A solução foi medir por grupo.
3. Modelo complexo não é automaticamente melhor. O Random Forest perdeu para a regressão logística em todos os cenários testados.
4. Dados importam mais que algoritmo. Com 1 ano o resultado variava muito, e com 2 anos estabilizou.

**Limitação conhecida:** o grupo "histórico de falhas" tem importância negativa (o modelo se ajusta demais a ele). Regularizar mais provavelmente resolve, mas escolher esse ajuste exige validação aninhada, para não "colar na prova". Ficou de fora para manter o código simples.

---

## 5. Comandos

```powershell
cd backend
venv\Scripts\activate

# Dados sintéticos
python manage.py gerar_historico_sintetico            # cria (730 dias, seed 42)
python manage.py gerar_historico_sintetico --limpar   # apaga só a empresa sintética
python manage.py gerar_historico_sintetico --dias 365 --seed 7

# Modelo
python manage.py treinar_modelo_risco                 # empresa sintética
python manage.py treinar_modelo_risco --empresa 1     # outra empresa (mostra o modo coleta)

# Testes
python manage.py test risco                           # 34 testes
python manage.py test                                 # suíte inteira: 467 testes, todos passando
```

Para rodar o projeto: backend com `python manage.py runserver` (porta 8000) e frontend com `cd frontend` e `npm run dev` (porta 3000). O front chama a API em `http://localhost:8000`, valor fixo em `frontend/lib/api.js`.

---

## 6. Próximos passos (Fase 3, ainda não iniciada)

1. **Endpoint** `GET /api/risco/previsoes/`, só para a empresa do usuário logado. Ele deve devolver:
   - por equipamento: probabilidade, **nível** (baixo, médio, alto) e o **fator principal** (o "por quê", usando os mesmos grupos da importância; na regressão logística dá para usar a contribuição de cada grupo);
   - o card do modelo: algoritmo, métricas, data do treino e se supera a referência;
   - o **modo coleta** quando não houver modelo: progresso de falhas e dias.
   - A função `treino.prever(empresa)` já existe e devolve as probabilidades ordenadas. O relatório fica em `treino.carregar(empresa)["relatorio"]`.
2. **Tela** na aba Relatórios → ML ([frontend/app/components/dashboard/relatorios/RelatoriosML.js](frontend/app/components/dashboard/relatorios/RelatoriosML.js), hoje uma vitrine). Ela deve ter:
   - o ranking "maior risco nos próximos 30 dias", com níveis em vez de porcentagens exatas;
   - o card do modelo com o selo **"treinado com dados sintéticos"**;
   - a barra de progresso do modo coleta;
   - os outros 3 cards como "em breve" ou removidos (decisão pendente).
3. **Retreino:** por enquanto é manual, pelo comando. No futuro pode virar uma task semanal no Celery.
4. **Pendências antigas:** decidir sobre a troca do modelo do Gemini no `settings.py`, revisar o README reescrito e organizar o frontend copiado numa branch e num PR.

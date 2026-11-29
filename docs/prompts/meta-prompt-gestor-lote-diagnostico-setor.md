# Meta prompt — Modais, cargo Gestor, ações em lote e diagnóstico do setor por IA

## 0. Missão

Implementar no **squad-ceny-pi** (Django + Next.js), nesta ordem:

1. **Modais só fecham pelo X** (e pelo Esc ou pelo botão Cancelar): o clique fora do modal deixa de fechá-lo.
2. **Cargo Gestor**: tem os poderes do admin, mas só sobre o(s) setor(es) dele.
3. **Ações em lote** nas abas Usuários e Inventário: seleção por checkbox (uma, várias ou todas) para **desativar ou reativar** de uma vez.
4. **Diagnóstico do setor por IA** no Mapa de Risco: o Gemini devolve um panorama dos problemas do setor a partir das OS vigentes e do histórico recente.

**Por que nessa ordem:** o Gestor muda quem pode usar as ações em lote e quem pode gerar o diagnóstico. Se o lote ou a IA vierem antes, as permissões deles precisariam ser refeitas.

**Motivação do Gestor:** um cliente comentou que o líder da Dispensa não deve gerir os acessos, os itens e as necessidades do grupo da Expedição, na mesma empresa. Hoje só existe o admin, que enxerga e altera a empresa toda.

---

## 1. Papel e postura

- Atue como engenheiro full stack sênior (Django/DRF + Next.js/React). Cuide em especial de **controle de acesso**: toda regra de permissão vale no backend; o frontend só esconde botões.
- Leia antes de editar e siga as convenções do código (seção 4). Mudanças focadas, sem refatorar o que não faz parte da tarefa.
- Relate com fidelidade: se um teste falhar, mostre a saída; se algo não foi verificado (ex.: teste visual no navegador), diga isso.

---

## 2. Decisões já tomadas com o dono do projeto (não reabrir)

| Tema | Decisão |
|---|---|
| Tecla Esc no modal | **Continua fechando.** Só o clique fora deixa de fechar. O botão Cancelar dos formulários continua existindo. |
| Ações em lote | **Só desativar e reativar**, nas duas abas. **Nada de exclusão em lote.** O inventário continua sem exclusão: equipamentos são desativados para preservar planos, histórico IoT e OS (PR #19). |
| Usuário compartilhado | Um técnico pode atender a Dispensa e a Expedição. O gestor **só edita, desativa ou exclui quem pertence apenas aos setores dele**. Usuário compartilhado com outro setor aparece **só para leitura**, e quem resolve é o admin. |
| Diagnóstico por IA | Usa as **OS vigentes + o histórico dos últimos 90 dias** (OS encerradas, reincidência, preventivas atrasadas, anomalias IoT). **Fica salvo**: a tela mostra o último diagnóstico com data e autor, e permite gerar de novo. |

---

## 3. Contexto verificado do projeto

### Stack
- **Backend**: Django 6, DRF, SimpleJWT, Celery. DRF **sem paginação** (as listagens devolvem arrays). IA via `google-genai` (Gemini).
- **Frontend**: Next.js 16 (App Router), React 19 com **React Compiler**, JavaScript, axios. Sem biblioteca de UI: estilos inline com os tokens `C` de `lib/constants.js` e os componentes de `app/components/ui/index.js` (`Modal`, `Btn`, `Badge`, `Input`, `Select`, `Ico`...).

### Perfis e escopo hoje
- `Usuario.perfil` (`usuarios/models.py`): `admin`, `tecnico` ou `operador`. Vai no JWT (`usuarios/token.py`) e o front lê de lá (`lib/auth.js::getUserProfile`, que também expõe `id`).
- `UsuarioSetor.perfil_no_setor` já tem a opção `gestor`, mas **ela não tem efeito nenhum** hoje. Só `tecnico` é usado (atribuição de OS).
- Visibilidade: `Equipamento`, `PlanoManutencao` e `OrdemServico` têm `QuerySet.visiveis_para(usuario)`. O **admin vê a empresa toda** e **os demais veem só os setores em que têm vínculo**. Como o gestor não é admin, ele já cai no filtro por setor **sem mudar nada**.
- A escrita é limitada ao admin em cerca de 15 pontos:
  - `usuarios/permissions.py::IsAdmin`, usado em `usuarios/views.py`, `empresas/views.py`, `equipamentos/views.py` e `manutencao/views.py`;
  - `ordens_servico/services.py::OrdemServicoService.usuario_e_admin`, usado em aprovar, rejeitar, reabrir, descartar o pré-diagnóstico e `desativar-abertas`;
  - `ordens_servico/diagnostico_ia.py::pode_gerar`;
  - `ordens_servico/resolvers.py::resolver_tecnico`, que valida a empresa do técnico.
- No front, cerca de 25 checagens `userType === "admin"`: `DashboardShell.js` (menu), `InventoryPage.js`, `TicketsPage.js`, `PreventivasPage.js`, `OtherPages.js` (mapa de risco) e `UsersPage.js`.
- Notificações (`notificacoes/services.py::NotificacaoService`): `notificar_abertura`, `notificar_os_sistema` e `notificar_plano_vencendo` avisam **só os admins** da empresa.

### O que a exclusão faz no banco (por isso o lote é só de desativação)
- Excluir um **usuário** deixa as OS sem `solicitante` e sem `tecnico` (`SET_NULL`) e apaga os vínculos (`CASCADE`). O indicador de carga dos técnicos perde histórico.
- Excluir um **equipamento** apaga os planos e as anomalias IoT (`CASCADE`). As OS ficam sem equipamento e **somem das listas**.
- A API **não impede o admin de excluir ou desativar a si mesmo**. Com "selecionar todos", isso fica fácil de acontecer.

### Desativação que já existe
- **Equipamento**: `PATCH /api/equipamentos/{id}/ {"status": "inativo"|"ativo"}`. As regras ficam em `EquipamentoSerializer.validate`: não desativa com OS em aberto e não reativa em setor inativo.
- **Usuário**: `PATCH /api/usuarios/{id}/ {"is_active": false}`. O login recusa usuário inativo (`usuarios/backends.py` usa `user_can_authenticate`).

### IA que já existe (reaproveitar)
- `ordens_servico/triagem_ia.py::consultar_gemini(instrucao, conteudo, schema, validar, contexto, rotulo)` já faz:
  - cliente com timeout;
  - saída em JSON schema;
  - retry com backoff;
  - tradução dos erros (`IAIndisponivel`, `LimiteIAAtingido`, `RespostaIAInvalida`).
- `ordens_servico/diagnostico_ia.py` é o modelo a seguir:
  - `PROMPT_SISTEMA` com as regras de segurança;
  - dados entre `<dados-{marcador}>` com `secrets.token_hex(8)` contra prompt injection;
  - `limpar_texto` para sanear;
  - `_registrar_log` sem nenhum texto da OS;
  - `MENSAGENS_DE_FALHA`;
  - gravação num model com `contexto_usado`.
- Limite de chamadas: `ScopedRateThrottle` com escopos em `config/settings.py::REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`, configuráveis por variável de ambiente.
- Testes de IA mockam `ordens_servico.triagem_ia.genai.Client` e `time.sleep` (ver `ordens_servico/test_diagnostico_ia.py`).

### Testes
- Django `TestCase` com `config/testutils.py` (`BaseTestCase`, `Cenario`, `criar_*`, `vincular`).
- **Ponto de partida: 453 testes passando e 1 erro de import** (`risco.test_modelo`, por falta de `numpy` no venv; não tem relação com esta tarefa).

---

## 4. Convenções obrigatórias

**Backend**
- Nomes, docstrings e mensagens em português do Brasil.
- Regra de negócio em `services` ou em módulos de domínio; views finas.
- Erros: `ValueError` → 400 `{"detail": ...}`; falta de permissão → 403 com mensagem em constante `MSG_...`; objeto fora do escopo → 404, pelo `get_queryset`.
- **Toda regra de acesso fica num lugar só** (`usuarios/escopo.py`). Nada de espalhar `perfil == "gestor"` pelas views.
- Migrations só aditivas. `python manage.py makemigrations --check` tem que ficar limpo.
- **Toda regra nova tem teste**, com escopo e permissão cobertos para os 4 perfis e para outra empresa.

**Frontend**
- Chamadas de API em `lib/<dominio>.js`; erros com `parseApiError` (`lib/erros.js`).
- Ações com efeito usam `ConfirmarAcaoModal`, não `confirm()`.
- Com o React Compiler ligado, não mute estado nem props.

**Git**
- Sem `Co-Authored-By` nos commits e sem rodapé "Generated with Claude Code" nos PRs.
- Não faça commit nem push sem pedido explícito.

---

## 5. Item 1 — Modal sem fechamento por clique fora

- Em `app/components/ui/index.js::Modal`, remova o `onClick={fechar}` do overlay. Mantenha o Esc (só o modal do topo da pilha), o X e o `bloquearFechamento`. Atualize o comentário do componente.
- O `NotificationPanel` não é modal (é um painel lateral) e continua fechando ao clicar fora.

**Aceite:** nenhum dos modais (cadastros, agendar preventiva, criar chamado, detalhe, confirmação, editar setor) fecha com clique fora. Todos fecham pelo X e pelo Esc.

---

## 6. Item 2 — Cargo Gestor

### 6.1 Modelo
- Novo valor `Usuario.Perfil.GESTOR = "gestor", "Gestor"`, com migration.
- **Setores do gestor** = os setores em que ele tem `UsuarioSetor`. O vínculo dele é gravado com `perfil_no_setor = "gestor"`.
- O backend aceita N setores. A tela de usuários continua com 1 setor por usuário, como hoje.

### 6.2 Módulo central de escopo (`usuarios/escopo.py`)
- `e_admin(usuario)`, `e_gestor(usuario)`, `pode_gerir(usuario)` (admin ou gestor).
- `setores_geridos(usuario)`: ids de setor. Admin → todos da empresa; gestor → os dos vínculos; demais → nenhum.
- `gere_setor(usuario, setor_id)`.
- `usuarios_geridos(usuario)`: queryset dos usuários que o usuário pode alterar. Para o gestor:
  - perfil `tecnico` ou `operador`;
  - pelo menos um vínculo;
  - **todos** os vínculos em setores dele.
- Permissão DRF `IsAdminOuGestor` em `usuarios/permissions.py`.

### 6.3 O que fica só com o admin
- Criar, editar, desativar e excluir **setor**, e editar os dados da **empresa**.
- Criar ou editar usuários com perfil `admin` ou `gestor`, e promover alguém a esses perfis. **Sem isso, um gestor poderia se promover a admin.**

### 6.4 O que o gestor faz (sempre só nos setores dele)
- **Usuários**:
  - lista os usuários com vínculo nos setores dele;
  - cria `tecnico` ou `operador` com o setor obrigatório num setor dele. A criação e o vínculo acontecem numa chamada só, com `id_setor` no POST, porque sem o vínculo o gestor não enxergaria o usuário recém-criado;
  - edita, desativa e exclui só quem está em `usuarios_geridos`;
  - a API devolve o campo `editavel` em cada usuário, para o front saber o que mostrar como só leitura.
- **Vínculos usuário-setor**: só de usuários geridos e para setores dele.
- **Equipamentos**: cria, edita, desativa e reativa só nos setores dele. Não pode mover um equipamento para um setor que não gere.
- **Planos preventivos**: todas as ações do admin, nos planos dos setores dele.
- **OS**:
  - aprovar, rejeitar, reabrir, descartar o pré-diagnóstico e desativar as abertas, nas OS que ele enxerga (o `get_queryset` já limita);
  - na aprovação, o técnico atribuído precisa ter vínculo num setor dele;
  - gerar o pré-diagnóstico.
- **Notificações**: os gestores ativos do setor do equipamento recebem os mesmos avisos que o admin (OS aguardando aprovação, OS gerada pelo sistema, preventiva vencendo). As mensagens deixam de dizer "pelo administrador".

### 6.5 Frontend
- `lib/auth.js`: `PERFIS.GESTOR`, o rótulo e a função `podeGerir(perfil)`.
- Menu "Usuários" visível para o gestor.
- Trocar `userType === "admin"` por `podeGerir(userType)` nas ações de gestão. **Continuam só admin:** cadastrar setor (Inventário) e editar ou desativar setor (Mapa de Risco).
- Usuários, para o gestor:
  - a função só oferece Técnico e Operador;
  - o setor é obrigatório e só lista os setores dele;
  - quem não é editável aparece sem os botões e com uma dica: "Usuário compartilhado com outro setor: só o administrador pode alterá-lo".
- O admin pode criar um gestor: escolhe "Gestor" e o setor, e o vínculo nasce com `perfil_no_setor = "gestor"`.
- A aba "Permissões" ganha o card do Gestor.
- Seed (`seed_mock_data`): incluir um gestor de demonstração.

### 6.6 Aceite
1. O gestor de A não vê nem altera nada do setor B pela API (404 ou 403), e testes cobrem cada recurso.
2. O gestor não cria nem promove ninguém a admin ou gestor (400 ou 403).
3. O gestor não edita um técnico que também está no setor B.
4. O gestor aprova uma OS do setor dele e recebe a notificação de abertura.
5. O admin continua com o mesmo comportamento de antes. Os testes antigos passam.

---

## 7. Item 3 — Ações em lote (desativar e reativar)

### 7.1 Backend
- `POST /api/usuarios/status-em-lote/` `{"ids": [...], "is_active": bool}` (admin ou gestor).
- `POST /api/equipamentos/status-em-lote/` `{"ids": [...], "status": "ativo"|"inativo"}` (admin ou gestor).
- **Tudo ou nada** (transação):
  - cada item passa pelas **mesmas regras** da ação individual. No equipamento, isso inclui OS em aberto e setor inativo;
  - se algum falhar, nada muda e a resposta é 400 com `{"detail", "erros": [{"id", "motivo"}]}`.
- Os ids precisam estar no escopo do usuário: `usuarios_geridos` para usuários, `visiveis_para` + `setores_geridos` para equipamentos.
- **Não é permitido incluir a si mesmo** no lote de usuários.
- Lista vazia, ids repetidos ou mais de 500 ids → 400.

### 7.2 Frontend
- Coluna de checkbox na tabela, só para quem gere.
- O checkbox do cabeçalho marca ou desmarca **só as linhas visíveis** (respeitando a busca) e fica no estado "indeterminado" quando a seleção é parcial.
- Linha não selecionável (o próprio usuário, ou um usuário só para leitura): checkbox desabilitado, com dica explicando o motivo.
- Com seleção ativa, aparece uma barra: "N selecionado(s) · Desativar · Reativar · Limpar seleção".
- A confirmação usa `ConfirmarAcaoModal` e diz o impacto: "N usuário(s) perderão o acesso imediatamente" ou "N equipamento(s) deixarão de gerar OS preventivas e alertas IoT".
- Depois do sucesso, a seleção é limpa e as linhas se atualizam. No erro, o modal mostra os motivos.

### 7.3 Aceite
1. Desativar 3 usuários numa chamada. Se um deles estiver fora do escopo, nada muda.
2. Desativar 3 equipamentos, um com OS em aberto → 400 com o motivo, e nenhum é desativado.
3. O próprio usuário logado não pode ser selecionado (front) nem enviado (API → 400).
4. "Selecionar todos" com busca ativa só seleciona os resultados da busca.

---

## 8. Item 4 — Diagnóstico do setor por IA

### 8.1 Backend
- Model `DiagnosticoSetor` (app `ordens_servico`, ao lado de `TriagemIA` e `DiagnosticoCausa`):
  - `setor` (FK, CASCADE), `nivel_atencao` (baixo/medio/alto), `resumo`;
  - `problemas` (JSON), `recomendacoes` (JSON), `limitacoes`;
  - `contexto_usado` (JSON com as contagens), `modelo_usado`, `gerado_em`, `gerado_por` (SET_NULL);
  - guarda o histórico; a tela mostra o mais recente.
- Módulo `ordens_servico/diagnostico_setor_ia.py`, no mesmo molde de `diagnostico_ia.py`.
- **Contexto** (textos saneados e cortados):
  - setor e equipamentos (tag, nome, tipo, status, IoT);
  - **OS vigentes** (aberta ou em andamento): id, título, descrição, prioridade, tipo, dias em aberto, equipamento, tipo de problema da triagem e causa provável do pré-diagnóstico;
  - **últimos 90 dias**: contagem de OS por equipamento e as corretivas encerradas mais recentes (título, data e relatório do técnico);
  - reincidência (2 ou mais corretivas no mesmo equipamento);
  - planos atrasados, com os dias de atraso;
  - anomalias IoT dos últimos 30 dias, por equipamento e severidade, marcadas como simuladas.
- **Resposta** (JSON schema):
  - `resumo` (1 a 4 frases) e `nivel_atencao`;
  - `problemas`: até 5, cada um com título, descrição, gravidade, tags dos equipamentos e ids das OS;
  - `recomendacoes`: até 5;
  - `limitacoes`: o que faltou nos dados.
  - **Tags e ids que não estavam no contexto são descartados** (proteção contra invenção).
- Regras:
  - setor inativo → 400;
  - setor sem OS vigentes e sem OS nos últimos 90 dias → 400 **sem chamar a IA**;
  - throttle no escopo `diagnostico_setor_ia` (`DIAGNOSTICO_SETOR_IA_THROTTLE_RATE`, padrão 5/min).
- Endpoints (ação no `SetorViewSet`):
  - `GET /api/setores/{id}/diagnostico-ia/` → `{"diagnostico": {...}|null, "pode_gerar": bool}`. Lê quem enxerga o setor: o admin, ou quem tem vínculo nele;
  - `POST` na mesma URL → gera e devolve o diagnóstico. Gera o admin ou o gestor do setor.

### 8.2 Frontend
- No painel lateral do Mapa de Risco: um botão "Diagnóstico IA", que abre um modal largo.
- O modal mostra:
  - nível, resumo, problemas (com as OS e as tags), recomendações e limitações;
  - "Gerado em dd/mm/aaaa hh:mm por Fulano · baseado em N OS vigentes, N OS em 90 dias...";
  - o aviso "Sugestão gerada por IA: confira antes de agir".
- O botão "Gerar diagnóstico" ou "Gerar novamente" aparece só com `pode_gerar`. Enquanto gera: "Analisando as OS do setor..." (pode levar até 30 s).
- Erros da IA aparecem com `parseApiError` (503, 502 e 429 já têm mensagens próprias no backend).

### 8.3 Aceite
1. O admin e o gestor do setor geram. Técnico e operador do setor só leem. Gestor de outro setor e outra empresa → 403 ou 404.
2. Os dados vão delimitados pelo marcador, e o texto das OS não escapa do bloco.
3. Uma resposta com tag ou id inexistente tem esses itens descartados.
4. Setor sem dados → 400, sem chamar o Gemini.
5. Resposta fora do schema → 502 e nada é gravado.
6. Nenhum teste faz chamada externa.

---

## 9. Ajuste feito depois: setores visíveis

Antes, `/api/setores/` devolvia **todos** os setores da empresa para qualquer usuário, enquanto equipamentos e OS só vinham dos setores com vínculo. No Mapa de Risco, isso fazia técnico, operador e gestor verem os setores sem vínculo com risco "Baixo" e 0 equipamentos, porque os dados deles não eram visíveis.

**Decisão:** `SetorViewSet.get_queryset` segue a regra do `visiveis_para`. O admin vê a empresa toda; os demais veem só os setores em que têm vínculo. Um setor sem vínculo responde 404, inclusive no diagnóstico por IA. As listas de setor das outras abas (Chamados, Preventivas, Inventário e Usuários) passam a mostrar só esses setores.

## 10. Fora do escopo (registrar, não fazer)

- Excluir em lote, ou editar outros campos em lote (ex.: trocar de setor).
- Usar a previsão de risco do app `risco` (ML) no diagnóstico, que depende do endpoint da Fase 3.

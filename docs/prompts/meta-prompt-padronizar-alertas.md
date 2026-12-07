# Meta prompt — Padronizar alertas e confirmações do frontend

## 0. Missão

No frontend do **squad-ceny-pi** (`frontend/`), eliminar:

1. **Os diálogos nativos do navegador**: `alert()`, `confirm()` e `prompt()`. Eles não seguem o visual do sistema, travam a aba, não mostram o erro da API de forma legível e não indicam "processando".
2. **Os alertas despadronizados**: caixas de erro, sucesso e aviso montadas à mão em cada tela, com cores, bordas, espaçamentos e `role` diferentes (inclusive `color: "red"` literal fora dos tokens).

E substituí-los pelos **padrões do sistema**:

- **Confirmação de ação** → `ConfirmarAcaoModal` (`app/components/dashboard/ConfirmarAcaoModal.js`), que já existe e já é a regra das convenções ("Ações com efeito usam `ConfirmarAcaoModal`, não `confirm()`").
- **Mensagem de feedback** (erro, sucesso, aviso, informação) → um componente **`Alerta`** em `app/components/ui/index.js`, promovido a partir do `Alerta` local de `PreventivasPage.js`, que é o mais completo hoje.

**Escopo: só frontend.** O backend não tem alertas de UI. Nenhuma regra de negócio, texto de domínio ou chamada de API muda.

---

## 1. Papel e postura

- Atue como engenheiro frontend sênior (Next.js 16 + React 19 com React Compiler, JavaScript, estilos inline com os tokens `C`).
- Leia antes de editar. Mudanças pequenas e mecânicas: trocar a forma de exibir, não o que é exibido nem quando.
- Não mute estado nem props (React Compiler).
- Relate com fidelidade: rode `npm run lint` e o `next build`; se algo não foi verificado no navegador, diga.

---

## 2. Inventário verificado (varredura de `frontend/app` e `frontend/lib`)

### 2.1 Diálogos nativos — 9 chamadas em 4 arquivos

| Arquivo | Função | Chamada | Destino |
|---|---|---|---|
| `pages/InventoryPage.js` | `handleDeletarEquip` | `confirm` + `alert` | **Remover a função**: não é usada por nenhum botão (o inventário desativa, não exclui). |
| `pages/InventoryPage.js` | `handleAlternarAtivo` | `confirm` + `alert` | `ConfirmarAcaoModal`; o erro da API aparece no modal. |
| `pages/OtherPages.js` (Mapa de Risco) | `handleAlternarSetorAtivo` | `alert` (setor com OS abertas) | `Alerta tipo="aviso"` no painel do setor, fechável. |
| `pages/OtherPages.js` | `handleAlternarSetorAtivo` | `confirm` + `alert` | `ConfirmarAcaoModal`; o erro da API aparece no modal. |
| `pages/TicketsPage.js` | `handleDesativarAbertas` | `confirm` | `ConfirmarAcaoModal` (variante `danger`). |
| `pages/UsersPage.js` | `handleExcluir` | `confirm` + `alert` | `ConfirmarAcaoModal` (variante `danger`). |

`prompt()` e `window.alert/confirm` não aparecem no projeto.

### 2.2 Alertas despadronizados

**Banners montados à mão** (5 variações de cor de borda, padding, raio e fonte):

| Arquivo | Estado | Tipo |
|---|---|---|
| `pages/PreventivasPage.js` | `Alerta` local (`aviso`, `erro`) | sucesso / erro → passa a importar o `Alerta` da `ui` |
| `pages/InventoryPage.js` | `aviso` (fechável), `erroEquipamentos` | sucesso / erro |
| `pages/OtherPages.js` (Configurações) | `error`, `success` | erro / sucesso |
| `pages/OverviewPage.js` | `erro` | erro |
| `pages/RelatoriosPage.js` | `erro` | erro |
| `pages/TicketsPage.js` | `erroRecursos`, `erroTickets`; nota "Anexos" | erro; info |
| `AgendarManutencaoModal.js` | `erroGeral` | erro |
| `DiagnosticoSetorModal.js` | `erro`; "Analisando..." | erro; info |
| `ConfirmarAcaoModal.js` | `erro` | erro |
| `TriagemIAChamado.js` | componente local `Aviso` (`amber`, `red`) | aviso / erro |
| `app/login/page.js` | `error` | erro |
| `app/page.js` (cadastro) | `erroGeral` | erro |

**Erros gerais de formulário como texto solto** (`<p>`/`<span>` vermelho, às vezes com `color: "red"` literal):

| Arquivo | Estado |
|---|---|
| `pages/InventoryPage.js` | `erroSetor`, `erroTipo`, `erroEquip` |
| `pages/OtherPages.js` | `erroSetor` |
| `pages/UsersPage.js` | `formErro` |
| `pages/TicketsPage.js` | `erroForm`, `erroAprovacao` |
| `TriagemIAChamado.js` | `erro` (revisão) |
| `DiagnosticoCausa.js` | `erro` (2 lugares) |

### 2.3 Fora do escopo (parecem alertas, mas são conteúdo ou indicador)

Não mexer: `FieldError` (erro **de campo**, embaixo do input — continua sendo o padrão para isso); cores por tipo do `NotificationPanel`; contador "problema(s) ativo(s)" do Mapa de Risco; cartão do pré-diagnóstico e "Causa confirmada" do `DiagnosticoCausa`; bloco roxo "Por que esta prioridade" da triagem; barra do `AcoesEmLote`; chips de permissão do `UsersPage`; termos LGPD e ícones da landing (`app/page.js`); avatares e `tint` de cards.

---

## 3. O padrão a criar: `Alerta` (`app/components/ui/index.js`)

```jsx
<Alerta tipo="erro|aviso|sucesso|info" onFechar={fn?} style={...?}>
  conteúdo (texto, <strong>, listas, botões)
</Alerta>
```

- **Cores = as do `Badge`** (mesma família de tokens e bordas): erro `redLight/#fecaca/redDark`, aviso `amberLight/#fde68a/amberDark`, sucesso `#f0fdf4/#bbf7d0/greenDark`, info `blueLight/#c7d7fd/blueDark`.
- **Ícone** à esquerda (`alert`, `alert`, `check`, `info`), padding `0.65rem 0.85rem`, raio 8, fonte `0.8rem`, `lineHeight 1.5`.
- **Acessibilidade**: `role="alert"` para erro; `role="status"` para os demais.
- **Fechar** opcional: botão com `Ico name="x"` e `aria-label="Fechar aviso"`.
- O conteúdo fica num `<div>` (aceita listas e botões, como os candidatos da triagem).
- `style` extra só para margem/posição; cor e forma não se sobrescrevem.

## 4. Regras de uso (critério de aceite)

1. `grep -rnE "\b(alert|confirm|prompt)\(" frontend/app frontend/lib` não encontra nada além de comentários.
2. Toda confirmação de ação com efeito usa `ConfirmarAcaoModal`. O erro da API aparece **dentro do modal** (lançar no `onConfirmar`), que fica aberto para nova tentativa.
3. Todo erro/sucesso/aviso de **tela ou formulário** usa `Alerta`. Erro **de campo** continua no `FieldError` (`Input`/`Select` com `error`).
4. Nenhum `color: "red"` literal; nenhum banner com cores à mão.
5. Textos e comportamento preservados (inclusive o aviso de sucesso que some sozinho em Preventivas).
6. `npm run lint` sem erros novos e `npm run build` passando.

---

## 5. Plano de programação

**Etapa 1 — Componente base**
1. Criar `Alerta` em `app/components/ui/index.js` (seção 3).
2. `ConfirmarAcaoModal`: trocar o banner de erro por `<Alerta tipo="erro">`.

**Etapa 2 — Diálogos nativos → `ConfirmarAcaoModal`** (padrão do `PreventivasPage`: um estado com o alvo da confirmação, o modal no fim do JSX e a ação em `onConfirmar` lançando o erro)
1. `InventoryPage.js`: remover `handleDeletarEquip` (código morto); `handleAlternarAtivo` passa a só abrir o modal (`confirmandoStatus = equip`), e a chamada à API vai para `confirmarAlternarAtivo`, sem `alert` (o erro sai por `parseApiError` no modal). O botão segue desabilitado via `alterandoStatusId`.
2. `OtherPages.js`: o bloqueio "há N OS em aberto" vira `avisoSetor` exibido como `Alerta tipo="aviso"` fechável no painel do setor (limpo ao trocar de setor); a confirmação vira `ConfirmarAcaoModal`, com a mesma mensagem.
3. `TicketsPage.js`: `handleDesativarAbertas` abre o modal (`variante="danger"`); o erro aparece no modal em vez de `erroTickets`.
4. `UsersPage.js`: `handleExcluir` abre o modal (`variante="danger"`, "Esta ação não pode ser desfeita.").

**Etapa 3 — Banners → `Alerta`**
`PreventivasPage` (remove o `Alerta` local), `InventoryPage`, `OtherPages` (Configurações), `OverviewPage`, `RelatoriosPage`, `TicketsPage` (inclui a nota "Anexos" como `info`), `AgendarManutencaoModal`, `DiagnosticoSetorModal` (inclui "Analisando..." como `info`), `TriagemIAChamado` (remove o `Aviso` local; amber → `aviso`, red → `erro`; o bloco roxo vira um `div` próprio, pois é conteúdo da IA), `login/page.js`, `app/page.js`.

**Etapa 4 — Erros gerais de formulário → `Alerta tipo="erro"`**
`InventoryPage` (3), `OtherPages` (1), `UsersPage` (1), `TicketsPage` (2), `TriagemIAChamado` (1), `DiagnosticoCausa` (2).

**Etapa 5 — Limpeza e verificação**
1. Remover imports que ficarem sem uso (`parseApiError`, `C`, `Ico`...) e adicionar `Alerta`/`ConfirmarAcaoModal` onde entrarem.
2. Rodar o grep do critério 1, `npm run lint` e `npm run build`.
3. Relatar o que foi verificado e o que precisa de teste manual no navegador (abrir cada modal de confirmação e forçar um erro da API).

---

## 6. Convenções (iguais às dos outros meta prompts)

- Nomes, comentários e textos em português do Brasil.
- Erros da API com `parseApiError` (`lib/erros.js`).
- Sem commit nem push sem pedido explícito. Sem `Co-Authored-By` nos commits e sem rodapé "Generated with Claude Code" nos PRs.

"use client";

import { useEffect, useMemo, useState } from "react";
import { C } from "@/lib/constants";
import { formatarPercentual } from "@/lib/confiabilidade";
import { formatarData } from "@/lib/datas";
import { parseApiError } from "@/lib/erros";
import { getPrevisoesRisco, NIVEIS_RISCO } from "@/lib/risco";
import { Badge, Ico } from "@/app/components/ui";
import { BarraPercentual } from "./Graficos";
import { Vazio } from "./Painel";

// Quantos equipamentos o ranking mostra antes de "Ver todos".
const TOPO = 10;

function Selo({ children, cor, fundo }) {
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "3px 10px",
        borderRadius: 999,
        background: fundo,
        color: cor,
        fontSize: "0.7rem",
        fontWeight: 650,
        whiteSpace: "nowrap",
      }}
    >
      <span style={{ width: 6, height: 6, borderRadius: "50%", background: cor }} />
      {children}
    </span>
  );
}

function numero(valor, casas = 2) {
  return valor.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
}

function Metrica({ label, valor, referencia, dica }) {
  return (
    <div style={{ background: C.gray50, border: `1px solid ${C.gray100}`, borderRadius: 8, padding: "0.6rem 0.7rem" }}>
      <div style={{ fontSize: "0.68rem", color: C.gray500 }} title={dica}>
        {label}
      </div>
      <div style={{ fontSize: "1.1rem", fontWeight: 700, color: C.gray900, marginTop: 2, fontVariantNumeric: "tabular-nums" }}>
        {valor}
      </div>
      {referencia && <div style={{ fontSize: "0.68rem", color: C.gray500, marginTop: 2 }}>{referencia}</div>}
    </div>
  );
}

function CartaoModelo({ modelo }) {
  const pesos = modelo.importancias.filter((i) => i.queda_roc_auc > 0);
  const maior = Math.max(...pesos.map((i) => i.queda_roc_auc), 0);
  return (
    <div
      style={{
        border: `1px solid ${C.gray200}`,
        borderRadius: 10,
        padding: "1rem",
        display: "flex",
        flexDirection: "column",
        gap: 14,
        background: C.white,
      }}
    >
      <div>
        <div style={{ fontSize: "0.7rem", color: C.gray500, fontWeight: 600, letterSpacing: "0.05em" }}>MODELO EM USO</div>
        <div style={{ fontSize: "0.95rem", fontWeight: 700, color: C.gray900, marginTop: 4 }}>{modelo.algoritmo_nome}</div>
        <div style={{ fontSize: "0.72rem", color: C.gray500, marginTop: 2 }}>
          Treinado em {formatarData(modelo.treinado_em)}
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
        <Metrica
          label="ROC-AUC"
          valor={numero(modelo.metricas.roc_auc)}
          referencia={`referência: ${numero(modelo.referencia.roc_auc)}`}
          dica="Capacidade de ordenar quem falha acima de quem não falha. 0,5 = sorteio, 1 = perfeito."
        />
        <Metrica
          label="Acerto no top 5"
          valor={formatarPercentual(modelo.metricas.acerto_top_k, 0)}
          referencia={`taxa média: ${formatarPercentual(modelo.taxa_base, 0)}`}
          dica="Dos 5 equipamentos de maior risco em cada semana, quantos falharam de fato."
        />
      </div>

      {modelo.supera_referencia ? (
        <Badge color="green">Supera a referência simples</Badge>
      ) : (
        <Badge color="amber">Não supera a referência simples</Badge>
      )}

      {pesos.length > 0 && (
        <div>
          <div style={{ fontSize: "0.78rem", fontWeight: 650, color: C.gray900, marginBottom: 8 }}>O que mais pesa</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {pesos.map((item) => (
              <div key={item.grupo}>
                <div style={{ fontSize: "0.72rem", color: C.gray600, marginBottom: 3 }}>{item.nome}</div>
                <BarraPercentual valor={item.queda_roc_auc / maior} cor={C.purple} />
              </div>
            ))}
          </div>
        </div>
      )}

      <p style={{ margin: 0, fontSize: "0.7rem", color: C.gray500, lineHeight: 1.5 }}>
        Avaliado em janelas de tempo sucessivas, sempre prevendo um período que o modelo não viu. Mostramos níveis em vez de
        porcentagens porque a ordem do ranking é confiável, mas o número exato não é.
      </p>
    </div>
  );
}

function FiltroNivel({ ativo, onChange, contagem }) {
  const opcoes = [{ valor: "", label: "Todos" }, ...Object.entries(NIVEIS_RISCO).map(([valor, n]) => ({ valor, label: n.label }))];
  return (
    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }} role="group" aria-label="Filtrar por nível de risco">
      {opcoes.map((o) => {
        const selecionado = ativo === o.valor;
        return (
          <button
            key={o.valor || "todos"}
            onClick={() => onChange(o.valor)}
            aria-pressed={selecionado}
            style={{
              all: "unset",
              cursor: "pointer",
              padding: "4px 10px",
              borderRadius: 999,
              fontSize: "0.72rem",
              fontWeight: 600,
              border: `1px solid ${selecionado ? C.gray900 : C.gray200}`,
              background: selecionado ? C.gray900 : C.white,
              color: selecionado ? C.white : C.gray600,
            }}
          >
            {o.label} · {contagem[o.valor] ?? 0}
          </button>
        );
      })}
    </div>
  );
}

function RankingRisco({ previsoes, horizonte }) {
  const [nivel, setNivel] = useState("");
  const [todos, setTodos] = useState(false);

  const contagem = useMemo(() => {
    const c = { "": previsoes.length };
    for (const p of previsoes) c[p.nivel] = (c[p.nivel] ?? 0) + 1;
    return c;
  }, [previsoes]);

  const filtradas = nivel ? previsoes.filter((p) => p.nivel === nivel) : previsoes;
  const visiveis = todos ? filtradas : filtradas.slice(0, TOPO);

  const th = {
    padding: "0.55rem 0.75rem",
    textAlign: "left",
    color: C.gray500,
    fontWeight: 600,
    fontSize: "0.68rem",
    letterSpacing: "0.05em",
    borderBottom: `1px solid ${C.gray200}`,
    whiteSpace: "nowrap",
  };
  const td = { padding: "0.65rem 0.75rem", color: C.gray700, fontSize: "0.78rem", verticalAlign: "top" };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, minWidth: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <span style={{ fontSize: "0.85rem", fontWeight: 650, color: C.gray900 }}>
          Maior risco nos próximos {horizonte} dias
        </span>
        <FiltroNivel ativo={nivel} onChange={setNivel} contagem={contagem} />
      </div>

      {!filtradas.length ? (
        <Vazio>{previsoes.length ? "Nenhum equipamento neste nível." : "Nenhum equipamento ativo para prever."}</Vazio>
      ) : (
        <div style={{ border: `1px solid ${C.gray200}`, borderRadius: 10, overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ background: C.gray50 }}>
                <th style={{ ...th, width: 36, textAlign: "right" }}>#</th>
                <th style={th}>EQUIPAMENTO</th>
                <th style={th}>RISCO</th>
                <th style={th}>PRINCIPAL FATOR</th>
              </tr>
            </thead>
            <tbody>
              {visiveis.map((p, i) => {
                const n = NIVEIS_RISCO[p.nivel];
                return (
                  <tr key={p.id_equipamento} style={{ borderBottom: i < visiveis.length - 1 ? `1px solid ${C.gray100}` : "none" }}>
                    <td style={{ ...td, textAlign: "right", color: C.gray400, fontVariantNumeric: "tabular-nums" }}>
                      {previsoes.indexOf(p) + 1}
                    </td>
                    <td style={{ ...td, minWidth: 170 }}>
                      <div style={{ fontWeight: 600, color: C.gray900 }}>{p.nome}</div>
                      <div style={{ fontSize: "0.68rem", color: C.gray500, marginTop: 2 }}>
                        {p.tag}
                        {p.setor_nome ? ` · ${p.setor_nome}` : ""}
                      </div>
                    </td>
                    <td style={td}>
                      <Badge color={n.cor}>{n.label}</Badge>
                    </td>
                    <td style={{ ...td, minWidth: 200 }}>
                      {p.fator_principal ? (
                        <>
                          <div style={{ fontWeight: 600, color: C.gray900 }}>{p.fator_principal.nome}</div>
                          <div style={{ fontSize: "0.7rem", color: C.gray500, marginTop: 2 }}>{p.fator_principal.detalhe}</div>
                        </>
                      ) : (
                        <span style={{ color: C.gray400 }}>Nenhum fator se destaca</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {filtradas.length > TOPO && (
        <button className="ceny-link" onClick={() => setTodos((v) => !v)} style={{ fontSize: "0.76rem", alignSelf: "flex-start" }}>
          {todos ? `Mostrar só os ${TOPO} primeiros` : `Ver todos (${filtradas.length})`}
        </button>
      )}

      <p style={{ margin: 0, fontSize: "0.7rem", color: C.gray500, lineHeight: 1.5 }}>
        Alto: risco pelo menos 1,5× a taxa média de falha da empresa. Baixo: menos da metade dela. O principal fator é o
        que mais aumenta o risco do equipamento em relação à média da frota.
      </p>
    </div>
  );
}

function Progresso({ label, atual, minimo, unidade }) {
  const completo = atual >= minimo;
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem", marginBottom: 6 }}>
        <span style={{ color: C.gray700, fontWeight: 600 }}>{label}</span>
        <span style={{ color: completo ? C.greenDark : C.gray500, fontVariantNumeric: "tabular-nums" }}>
          {Math.min(atual, minimo).toLocaleString("pt-BR")} de {minimo.toLocaleString("pt-BR")} {unidade}
        </span>
      </div>
      <BarraPercentual valor={atual / minimo} cor={completo ? C.green : C.purple} />
    </div>
  );
}

function ModoColeta({ coleta }) {
  return (
    <div
      style={{
        border: `1px dashed ${C.gray300}`,
        borderRadius: 10,
        padding: "1.5rem",
        display: "flex",
        flexDirection: "column",
        gap: 16,
        maxWidth: 560,
        margin: "0 auto",
        width: "100%",
        boxSizing: "border-box",
      }}
    >
      <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
        <span
          style={{
            width: 38,
            height: 38,
            borderRadius: 10,
            background: C.purpleLight,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            flexShrink: 0,
          }}
        >
          <Ico name="cpu" size={18} color={C.purple} />
        </span>
        <div>
          <div style={{ fontSize: "0.9rem", fontWeight: 650, color: C.gray900 }}>
            {coleta.suficiente ? "Histórico suficiente para treinar" : "Coletando dados para o modelo"}
          </div>
          <p style={{ margin: "4px 0 0", fontSize: "0.78rem", color: C.gray500, lineHeight: 1.5 }}>
            {coleta.suficiente
              ? "A empresa já tem histórico para o primeiro treino. Peça ao administrador do sistema para treinar o modelo."
              : "O modelo aprende com as falhas registradas nas ordens de serviço. Cada OS corretiva concluída aproxima a empresa do primeiro treino."}
          </p>
        </div>
      </div>
      <Progresso label="Falhas registradas" atual={coleta.falhas} minimo={coleta.min_falhas} unidade="falhas" />
      <Progresso label="Tempo de histórico" atual={coleta.dias_historico} minimo={coleta.min_dias} unidade="dias" />
    </div>
  );
}

export function RelatoriosML({ setor }) {
  const [dados, setDados] = useState(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState(null);

  useEffect(() => {
    let ativo = true;
    getPrevisoesRisco()
      .then((d) => ativo && setDados(d))
      .catch((e) => ativo && setErro(parseApiError(e, "Não foi possível carregar a previsão de risco.")))
      .finally(() => ativo && setCarregando(false));
    return () => {
      ativo = false;
    };
  }, []);

  const previsoes = useMemo(() => {
    const lista = dados?.previsoes ?? [];
    return setor ? lista.filter((p) => String(p.id_setor) === setor) : lista;
  }, [dados, setor]);

  const horizonte = dados?.horizonte_dias ?? 30;

  return (
    <section
      style={{
        background: C.white,
        border: `1px solid ${C.gray200}`,
        borderRadius: 12,
        boxShadow: C.shadowCard,
        overflow: "hidden",
      }}
    >
      <header
        style={{
          padding: "1.15rem 1.25rem",
          borderBottom: `1px solid ${C.gray100}`,
          background: `linear-gradient(135deg, ${C.purpleLight}, ${C.white} 60%)`,
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", gap: 12, alignItems: "center", minWidth: 0 }}>
          <span
            style={{
              width: 38,
              height: 38,
              borderRadius: 10,
              background: C.purple,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
            }}
          >
            <Ico name="sparkle" size={18} color={C.white} />
          </span>
          <div style={{ minWidth: 0 }}>
            <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700, color: C.gray900 }}>Previsão de risco de falha</h3>
            <p style={{ margin: "3px 0 0", fontSize: "0.76rem", color: C.gray500 }}>
              Chance de cada equipamento falhar nos próximos {horizonte} dias, aprendida com o histórico de OS da empresa.
            </p>
          </div>
        </div>
        {dados && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {dados.estado === "ativo" ? (
              <Selo cor={C.greenDark} fundo="#f0fdf4">
                Modelo ativo
              </Selo>
            ) : (
              <Selo cor={C.amberDark} fundo={C.amberLight}>
                Modo coleta
              </Selo>
            )}
            {dados.modelo?.dados_sinteticos && (
              <Selo cor={C.purple} fundo={C.purpleLight}>
                Treinado com dados sintéticos
              </Selo>
            )}
          </div>
        )}
      </header>

      <div style={{ padding: "1.25rem" }}>
        {carregando ? (
          <Vazio>Carregando previsão...</Vazio>
        ) : erro ? (
          <div
            role="alert"
            style={{
              padding: "0.75rem 1rem",
              borderRadius: 10,
              border: "1px solid #fecaca",
              color: C.redDark,
              background: C.redLight,
              fontSize: "0.8rem",
            }}
          >
            {erro}
          </div>
        ) : dados.estado === "coleta" ? (
          <ModoColeta coleta={dados.coleta} />
        ) : (
          <div className="ceny-ml-grid">
            <CartaoModelo modelo={dados.modelo} />
            <RankingRisco previsoes={previsoes} horizonte={horizonte} />
          </div>
        )}
      </div>
    </section>
  );
}

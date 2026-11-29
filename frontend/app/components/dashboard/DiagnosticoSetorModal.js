"use client";

import { useEffect, useState } from "react";
import { C } from "@/lib/constants";
import { parseApiError } from "@/lib/erros";
import { gerarDiagnosticoSetor, getDiagnosticoSetor } from "@/lib/setores";
import { Badge, Btn, Ico, Modal } from "@/app/components/ui";

// Diagnóstico geral do setor por IA (Mapa de Risco). Mostra o último
// diagnóstico salvo e, para quem gere o setor (pode_gerar), permite gerar
// outro. A API devolve { diagnostico: {...} | null, pode_gerar }.

const NIVEL = {
  baixo: { cor: "green", rotulo: "Atenção baixa" },
  medio: { cor: "amber", rotulo: "Atenção média" },
  alto: { cor: "red", rotulo: "Atenção alta" },
};

const GRAVIDADE = {
  baixa: { cor: "gray", rotulo: "Baixa" },
  media: { cor: "amber", rotulo: "Média" },
  alta: { cor: "red", rotulo: "Alta" },
};

const tituloSecao = {
  margin: "0 0 6px",
  fontSize: "0.7rem",
  fontWeight: 600,
  letterSpacing: "0.05em",
  color: C.gray400,
};

function formatarDataHora(dt) {
  return new Date(dt).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

function plural(n, singular, pluralTexto) {
  return `${n} ${n === 1 ? singular : pluralTexto}`;
}

// "baseado em 3 OS vigentes, 12 OS em 90 dias, 2 preventivas atrasadas..."
function baseDoDiagnostico(contexto = {}) {
  const partes = [
    plural(contexto.os_vigentes ?? 0, "OS vigente", "OS vigentes"),
    plural(contexto.os_90_dias ?? 0, "OS encerrada em 90 dias", "OS encerradas em 90 dias"),
  ];
  if (contexto.reincidentes) {
    partes.push(plural(contexto.reincidentes, "equipamento reincidente", "equipamentos reincidentes"));
  }
  if (contexto.planos_atrasados) {
    partes.push(plural(contexto.planos_atrasados, "preventiva atrasada", "preventivas atrasadas"));
  }
  if (contexto.anomalias_iot) {
    partes.push(
      `${plural(contexto.anomalias_iot, "anomalia IoT", "anomalias IoT")}${contexto.iot_simulado ? " (simuladas)" : ""}`,
    );
  }
  return partes.join(", ");
}

export function DiagnosticoSetorModal({ setor, onClose }) {
  const [dados, setDados] = useState(null); // { diagnostico, pode_gerar }
  const [carregando, setCarregando] = useState(true);
  const [gerando, setGerando] = useState(false);
  const [erro, setErro] = useState(null);

  const idSetor = setor?.id;

  useEffect(() => {
    if (!idSetor) return undefined;
    let ativo = true;
    setCarregando(true);
    setErro(null);
    setDados(null);
    getDiagnosticoSetor(idSetor)
      .then((resposta) => ativo && setDados(resposta))
      .catch((e) => ativo && setErro(parseApiError(e, "Não foi possível carregar o diagnóstico.")))
      .finally(() => ativo && setCarregando(false));
    return () => {
      ativo = false;
    };
  }, [idSetor]);

  async function gerar() {
    setGerando(true);
    setErro(null);
    try {
      setDados(await gerarDiagnosticoSetor(idSetor));
    } catch (e) {
      setErro(parseApiError(e, "Não foi possível gerar o diagnóstico. Tente novamente."));
    } finally {
      setGerando(false);
    }
  }

  const diagnostico = dados?.diagnostico;
  const nivel = diagnostico ? NIVEL[diagnostico.nivel_atencao] : null;

  return (
    <Modal
      open={Boolean(setor)}
      onClose={onClose}
      title={`Diagnóstico IA · ${setor?.label ?? ""}`}
      width={680}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
        {carregando && (
          <p style={{ margin: 0, fontSize: "0.82rem", color: C.gray400 }}>Carregando...</p>
        )}

        {erro && (
          <div
            role="alert"
            style={{
              padding: "0.6rem 0.8rem",
              background: C.redLight,
              border: "1px solid #fecaca",
              borderRadius: 8,
              color: C.redDark,
              fontSize: "0.8rem",
            }}
          >
            {erro}
          </div>
        )}

        {!carregando && dados && !diagnostico && !gerando && (
          <div
            style={{
              padding: "1.25rem",
              background: C.gray50,
              border: `1px dashed ${C.gray200}`,
              borderRadius: 8,
              textAlign: "center",
              fontSize: "0.82rem",
              color: C.gray500,
            }}
          >
            <Ico name="sparkle" size={22} color={C.gray300} />
            <p style={{ margin: "0.5rem 0 0" }}>
              Este setor ainda não tem diagnóstico.
              {dados.pode_gerar
                ? " A IA analisa as OS vigentes e o histórico dos últimos 90 dias e aponta os principais problemas."
                : " Só o administrador ou o gestor do setor podem gerar."}
            </p>
          </div>
        )}

        {gerando && (
          <div
            role="status"
            style={{
              padding: "1rem",
              background: C.blueLight,
              border: "1px solid #c7d7fd",
              borderRadius: 8,
              fontSize: "0.82rem",
              color: C.blueDark,
            }}
          >
            Analisando as OS do setor... isso pode levar até 30 segundos.
          </div>
        )}

        {diagnostico && !gerando && (
          <>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              {nivel && <Badge color={nivel.cor}>{nivel.rotulo}</Badge>}
              <span style={{ fontSize: "0.75rem", color: C.gray400 }}>
                Gerado em {formatarDataHora(diagnostico.gerado_em)}
                {diagnostico.gerado_por_nome ? ` por ${diagnostico.gerado_por_nome}` : ""}
              </span>
            </div>

            <p style={{ margin: 0, fontSize: "0.88rem", color: C.gray800, lineHeight: 1.55, whiteSpace: "pre-wrap" }}>
              {diagnostico.resumo}
            </p>

            {diagnostico.problemas.length > 0 && (
              <section>
                <h4 style={tituloSecao}>PRINCIPAIS PROBLEMAS</h4>
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {diagnostico.problemas.map((problema, i) => {
                    const gravidade = GRAVIDADE[problema.gravidade] ?? GRAVIDADE.media;
                    return (
                      <div
                        key={i}
                        style={{
                          padding: "0.7rem 0.85rem",
                          border: `1px solid ${C.gray200}`,
                          borderRadius: 8,
                          background: C.white,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "flex-start" }}>
                          <strong style={{ fontSize: "0.83rem", color: C.gray900 }}>{problema.titulo}</strong>
                          <Badge color={gravidade.cor}>{gravidade.rotulo}</Badge>
                        </div>
                        <p style={{ margin: "4px 0 0", fontSize: "0.8rem", color: C.gray600, lineHeight: 1.5 }}>
                          {problema.descricao}
                        </p>
                        {(problema.equipamentos.length > 0 || problema.ordens.length > 0) && (
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                            {problema.equipamentos.map((tag) => (
                              <Badge key={tag} color="blue">{tag}</Badge>
                            ))}
                            {problema.ordens.map((id) => (
                              <Badge key={id} color="gray">OS #{id}</Badge>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {diagnostico.recomendacoes.length > 0 && (
              <section>
                <h4 style={tituloSecao}>RECOMENDAÇÕES</h4>
                <ol style={{ margin: 0, paddingLeft: "1.2rem", fontSize: "0.82rem", color: C.gray700, lineHeight: 1.6 }}>
                  {diagnostico.recomendacoes.map((recomendacao, i) => (
                    <li key={i}>{recomendacao}</li>
                  ))}
                </ol>
              </section>
            )}

            {diagnostico.limitacoes && (
              <section>
                <h4 style={tituloSecao}>LIMITAÇÕES DOS DADOS</h4>
                <p style={{ margin: 0, fontSize: "0.8rem", color: C.gray600, lineHeight: 1.5 }}>
                  {diagnostico.limitacoes}
                </p>
              </section>
            )}

            <p style={{ margin: 0, fontSize: "0.72rem", color: C.gray400, lineHeight: 1.5 }}>
              Baseado em {baseDoDiagnostico(diagnostico.contexto_usado)}. Sugestão gerada por IA
              ({diagnostico.modelo_usado}): confira antes de agir.
            </p>
          </>
        )}

        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
          <Btn variant="ghost" onClick={onClose}>
            Fechar
          </Btn>
          {dados?.pode_gerar && (
            <Btn icon="sparkle" onClick={gerar} disabled={gerando || carregando}>
              {gerando ? "Gerando..." : diagnostico ? "Gerar novamente" : "Gerar diagnóstico"}
            </Btn>
          )}
        </div>
      </div>
    </Modal>
  );
}

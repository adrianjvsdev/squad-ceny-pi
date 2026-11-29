"use client";

import { useState, useEffect, useCallback } from "react";
import { C, NOME_MAX_LENGTH } from "@/lib/constants";
import {
  Badge,
  Btn,
  Checkbox,
  Ico,
  Input,
  IoTBadge,
  Modal,
  Select,
} from "@/app/components/ui";
import { useSelecaoEmLote } from "@/app/hooks/useSelecaoEmLote";
import { PERFIS, podeGerir } from "@/lib/auth";
import { getSetores, createSetor } from "@/lib/setores";
import * as equipamentosAPI from "@/lib/equipamentos";
import { formatarData } from "@/lib/datas";
import { listPlanos } from "@/lib/planosManutencao";
import { getSetoresGeridos, getUsuarioSetores } from "@/lib/usuarios";
import { AcoesEmLote } from "../AcoesEmLote";
import { AgendarManutencaoModal } from "../AgendarManutencaoModal";
import { PlanosDoEquipamento } from "../preventivas/PlanosDoEquipamento";
import { PrazoManutencao } from "../preventivas/PrazoManutencao";

// Junta ao equipamento da API os dados de manutenção e IoT exibidos na tabela.
// proximaPorEquip vem de uma única chamada de planos (proximaExecucaoPorEquipamento).
async function enriquecer(equip, tiposMap, proximaPorEquip) {
  const iotStatus = equip.tem_iot
    ? await equipamentosAPI.getIoTStatus(equip.id_equipamento)
    : null;

  return equipamentosAPI.enriquecerEquipamento(
    equip,
    tiposMap[equip.id_tipo],
    proximaPorEquip[equip.id_equipamento] ?? null,
    iotStatus,
  );
}

// Sem os planos a tabela ainda funciona (só sem a data vinda deles).
async function carregarProximasDosPlanos() {
  try {
    return equipamentosAPI.proximaExecucaoPorEquipamento(
      await listPlanos({ ativo: "true" }),
    );
  } catch (err) {
    console.error("Erro ao carregar planos de manutenção:", err);
    return {};
  }
}

function EquipmentTooltip({ equip }) {
  const [show, setShow] = useState(false);
  const statusColor = (s) =>
    s === "Operacional" ? "green" : s === "Em Manutenção" ? "amber" : "red";

  return (
    <div
      style={{ position: "relative", display: "inline-block" }}
      onMouseEnter={() => setShow(true)}
      onMouseLeave={() => setShow(false)}
    >
      <span
        style={{
          cursor: "pointer",
          color: C.blue,
          fontWeight: 600,
          fontSize: "0.82rem",
        }}
      >
        {equip.name}
      </span>
      {show && (
        <div
          style={{
            position: "absolute",
            left: 0,
            top: "calc(100% + 8px)",
            zIndex: 100,
            background: C.white,
            border: `1px solid ${C.gray200}`,
            borderRadius: 12,
            boxShadow: C.shadowCard,
            padding: "0.85rem",
            width: 260,
            boxSizing: "border-box",
            boxShadow: "0 8px 24px rgba(0,0,0,0.12)",
            animation: "fadeIn 0.15s ease",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "flex-start",
              gap: 8,
              marginBottom: 8,
            }}
          >
            <div style={{ minWidth: 0, flex: 1 }}>
              <div
                style={{
                  fontWeight: 700,
                  color: C.gray900,
                  fontSize: "0.82rem",
                  minWidth: 0,
                  overflowWrap: "anywhere",
                }}
              >
                {equip.name}
              </div>
              <div
                style={{
                  fontSize: "0.72rem",
                  color: C.gray400,
                  overflowWrap: "anywhere",
                }}
              >
                {equip.id} · {equip.setor}
              </div>
            </div>
            <div style={{ flexShrink: 0 }}>
              <Badge color={statusColor(equip.status)}>{equip.status}</Badge>
            </div>
          </div>
          {equip.iot && (
            <div
              style={{
                background: "linear-gradient(135deg, #f5f9ff 0%, #ecf3ff 100%)",
                border: "1px solid #d6e3fd",
                borderRadius: 8,
                padding: "0.6rem",
                marginBottom: 8,
              }}
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  marginBottom: 6,
                }}
              >
                <IoTBadge />
                <span style={{ fontSize: "0.7rem", color: C.gray500 }}>
                  Dados em tempo real
                </span>
              </div>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "1fr 1fr 1fr",
                  gap: 4,
                }}
              >
                {[
                  ["🌡", "Temp", equip.temp],
                  ["⚡", "RPM", equip.rpm],
                  ["🔵", "Pressão", equip.pressao],
                ].map(([icon, label, val]) => (
                  <div key={label} style={{ textAlign: "center" }}>
                    <div style={{ fontSize: "0.68rem", color: "#64748b" }}>
                      {label}
                    </div>
                    <div
                      style={{
                        fontWeight: 700,
                        color: C.gray900,
                        fontSize: "0.78rem",
                      }}
                    >
                      {val}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
          <div style={{ fontSize: "0.72rem", color: C.gray500 }}>
            <div>
              Última manutenção: <strong>{equip.lastMaint}</strong>
            </div>
            <div>
              Próxima manutenção: <strong>{equip.nextMaint}</strong>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function InventoryPage({ userType }) {
  // Admin e gestor gerem equipamentos (o gestor, só nos setores dele: o
  // backend garante). Cadastrar setor é da empresa toda: só o admin.
  const gere = podeGerir(userType);
  const souAdmin = userType === PERFIS.ADMIN;
  // ─── Equipamentos e tipos ──────────────────────────────────────────────────
  const [equipamentos, setEquipamentos] = useState([]);
  const [tipos, setTipos] = useState({});
  // { [id_equipamento]: próxima execução dos planos ativos }
  const [proximaPorEquip, setProximaPorEquip] = useState({});

  // ─── Agendamento de preventivas ───────────────────────────────────────────
  const [tecnicos, setTecnicos] = useState([]);
  // idEquipamento: agendar novo travado nele; plano: editar um existente.
  const [agendar, setAgendar] = useState({ open: false, idEquipamento: null, plano: null });
  // Muda a cada agendamento salvo, para recarregar os planos do detalhe.
  const [versaoPlanos, setVersaoPlanos] = useState(0);
  const [loadingEquipamentos, setLoadingEquipamentos] = useState(true);
  const [erroEquipamentos, setErroEquipamentos] = useState(null);

  // ─── Setores ──────────────────────────────────────────────────────────────
  const [setores, setSetores] = useState([]);
  const [setoresGeridos, setSetoresGeridos] = useState([]); // ids
  const [loadingSetores, setLoadingSetores] = useState(true);
  const [showSectorModal, setShowSectorModal] = useState(false);
  const [showEquipModal, setShowEquipModal] = useState(false);
  const [showTypeModal, setShowTypeModal] = useState(false);
  const [search, setSearch] = useState("");
  const [filterStatus, setFilterStatus] = useState("all");
  const [selectedEquip, setSelectedEquip] = useState(null);

  // Form setor
  const [nomeSetor, setNomeSetor] = useState("");
  const [salvandoSetor, setSalvandoSetor] = useState(false);
  const [erroSetor, setErroSetor] = useState(null);

  // Form equipamento
  const [formEquip, setFormEquip] = useState({
    nome: "",
    tag: "",
    id_tipo: "",
    id_setor: "",
    tem_iot: false,
  });
  const [salvandoEquip, setSalvandoEquip] = useState(false);
  const [erroEquip, setErroEquip] = useState(null);
  // id do equipamento em edição; null = modal em modo de cadastro
  const [editandoEquipId, setEditandoEquipId] = useState(null);
  const [alterandoStatusId, setAlterandoStatusId] = useState(null);
  // Mensagem de sucesso no topo da página (TAG gerada, agendamento salvo).
  const [aviso, setAviso] = useState(null);

  // Form tipo de equipamento
  const [formTipo, setFormTipo] = useState({
    nome: "",
    descricao: "",
  });
  const [salvandoTipo, setSalvandoTipo] = useState(false);
  const [erroTipo, setErroTipo] = useState(null);

  // ─── Carregar setores ──────────────────────────────────────────────────────

  const carregarSetores = useCallback(async () => {
    setLoadingSetores(true);
    try {
      const data = await getSetores();
      setSetores(data);
    } catch {
      // Silencioso — tabela continua funcionando com os mockados
    } finally {
      setLoadingSetores(false);
    }
  }, []);

  useEffect(() => {
    carregarSetores();
  }, [carregarSetores]);

  // Setores em que o usuário pode cadastrar ou mover equipamentos.
  useEffect(() => {
    if (!gere) return;
    getSetoresGeridos()
      .then(setSetoresGeridos)
      .catch((err) => console.error("Erro ao carregar setores geridos:", err));
  }, [gere]);

  // ─── Carregar equipamentos ──────────────────────────────────────────────────

  const carregarEquipamentos = useCallback(async () => {
    setLoadingEquipamentos(true);
    setErroEquipamentos(null);
    try {
      // 1. Equipamentos, tipos (para mapear) e planos, em paralelo
      const [equips, tiposData, proximas] = await Promise.all([
        equipamentosAPI.listEquipamentos(),
        equipamentosAPI.listTipos(),
        carregarProximasDosPlanos(),
      ]);
      const tiposMap = {};
      tiposData.forEach((tipo) => {
        tiposMap[tipo.id_tipo] = tipo;
      });
      setTipos(tiposMap);
      setProximaPorEquip(proximas);

      // 2. Enriquecer cada equipamento com manutenção + IoT (IoT em paralelo)
      const equipamentosEnriquecidos = await Promise.all(
        equips.map((equip) => enriquecer(equip, tiposMap, proximas)),
      );

      setEquipamentos(equipamentosEnriquecidos);
    } catch (err) {
      console.error("Erro ao carregar equipamentos:", err);
      setErroEquipamentos("Erro ao carregar equipamentos. Tente novamente.");
    } finally {
      setLoadingEquipamentos(false);
    }
  }, []);

  useEffect(() => {
    carregarEquipamentos();
  }, [carregarEquipamentos]);

  // Técnicos para o "técnico sugerido" do agendamento (admin ou gestor agenda).
  useEffect(() => {
    if (!gere) return;
    getUsuarioSetores()
      .then(setTecnicos)
      .catch((err) => console.error("Erro ao carregar técnicos:", err));
  }, [gere]);

  // ─── Handlers agendamento ──────────────────────────────────────────────────

  // Formato da API de equipamentos, esperado pelo modal de agendar.
  const equipamentosParaAgendar = equipamentos.map((eq) => ({
    id_equipamento: eq.id_equipamento,
    tag: eq.tag,
    nome: eq.name,
    setor_nome: eq.setor,
    id_setor: eq.id_setor,
    status: eq.statusBackend,
  }));

  async function aoSalvarAgendamento(plano) {
    const editando = Boolean(agendar.plano);
    setAgendar({ open: false, idEquipamento: null, plano: null });
    setAviso(
      editando
        ? `Agendamento de ${plano.equipamento_tag} atualizado.`
        : `Manutenção agendada para ${plano.equipamento_tag}. Primeira execução em ${formatarData(plano.proxima_execucao)}. Acompanhe na aba Preventivas.`,
    );
    setVersaoPlanos((v) => v + 1);

    // Atualiza só a "próxima manutenção" das linhas, sem recarregar o IoT.
    const proximas = await carregarProximasDosPlanos();
    setProximaPorEquip(proximas);
    const atualizar = (eq) =>
      equipamentosAPI.comProximaDoPlano(eq, proximas[eq.id_equipamento] ?? null);
    setEquipamentos((prev) => prev.map(atualizar));
    setSelectedEquip((atual) => (atual ? atualizar(atual) : atual));
  }

  // ─── Handlers setor ────────────────────────────────────────────────────────

  function abrirModalSetor() {
    setNomeSetor("");
    setErroSetor(null);
    setShowSectorModal(true);
  }

  function fecharModalSetor() {
    setShowSectorModal(false);
    setNomeSetor("");
    setErroSetor(null);
  }

  async function handleCadastrarSetor() {
    setErroSetor(null);
    if (!nomeSetor.trim()) return setErroSetor("Nome do setor é obrigatório.");

    setSalvandoSetor(true);
    try {
      await createSetor(nomeSetor.trim());
      await carregarSetores();
      fecharModalSetor();
    } catch (e) {
      const detail = e?.response?.data;
      if (detail && typeof detail === "object") {
        const msgs = Object.values(detail).flat().join(" ");
        setErroSetor(msgs);
      } else {
        setErroSetor("Erro ao cadastrar setor. Tente novamente.");
      }
    } finally {
      setSalvandoSetor(false);
    }
  }

  // ─── Handlers equipamento ──────────────────────────────────────────────────

  function abrirModalEquip() {
    setFormEquip({
      nome: "",
      tag: "",
      id_tipo: "",
      id_setor: "",
      tem_iot: false,
    });
    setEditandoEquipId(null);
    setErroEquip(null);
    setShowEquipModal(true);
  }

  function abrirModalEditarEquip(equip) {
    setFormEquip({
      nome: equip.name,
      tag: equip.tag,
      id_tipo: equip.id_tipo != null ? String(equip.id_tipo) : "",
      id_setor: equip.id_setor != null ? String(equip.id_setor) : "",
      tem_iot: Boolean(equip.iot),
    });
    setEditandoEquipId(equip.id_equipamento);
    setErroEquip(null);
    setShowEquipModal(true);
  }

  function fecharModalEquip() {
    setShowEquipModal(false);
    setFormEquip({
      nome: "",
      tag: "",
      id_tipo: "",
      id_setor: "",
      tem_iot: false,
    });
    setEditandoEquipId(null);
    setErroEquip(null);
  }

  async function handleSalvarEquip() {
    setErroEquip(null);

    if (!formEquip.nome.trim()) {
      return setErroEquip("Nome do equipamento é obrigatório.");
    }
    if (!formEquip.id_tipo) {
      return setErroEquip("Tipo é obrigatório.");
    }
    if (!formEquip.id_setor) {
      return setErroEquip("Setor é obrigatório.");
    }

    setSalvandoEquip(true);
    try {
      const payload = {
        nome: formEquip.nome.trim(),
        id_tipo: formEquip.id_tipo,
        id_setor: formEquip.id_setor,
        tem_iot: formEquip.tem_iot,
      };
      if (editandoEquipId) {
        // O status não passa por aqui: muda só pelo botão Desativar/Reativar.
        const atualizado = await equipamentosAPI.atualizarEquipamento(
          editandoEquipId,
          payload,
        );
        const enriquecido = await enriquecer(atualizado, tipos, proximaPorEquip);
        setEquipamentos((prev) =>
          prev.map((e) =>
            e.id_equipamento === enriquecido.id_equipamento ? enriquecido : e,
          ),
        );
        fecharModalEquip();
      } else {
        const criado = await equipamentosAPI.criarEquipamento({ ...payload, status: "ativo" });
        fecharModalEquip();
        setAviso(`${criado.nome} cadastrado com a TAG ${criado.tag}.`);
        await carregarEquipamentos();
      }
    } catch (e) {
      const detail = e?.response?.data;
      if (detail && typeof detail === "object") {
        const msgs = Object.values(detail).flat().join(" ");
        setErroEquip(msgs);
      } else {
        setErroEquip(
          editandoEquipId
            ? "Erro ao salvar equipamento. Tente novamente."
            : "Erro ao cadastrar equipamento. Tente novamente.",
        );
      }
    } finally {
      setSalvandoEquip(false);
    }
  }

  async function handleDeletarEquip(id) {
    if (!confirm("Tem certeza que deseja deletar este equipamento?")) return;

    try {
      await equipamentosAPI.deletarEquipamento(id);
      await carregarEquipamentos();
    } catch (e) {
      alert("Erro ao deletar equipamento.");
    }
  }

  async function handleAlternarAtivo(equip) {
    const desativar = equip.statusBackend !== "inativo";
    const mensagem = desativar
      ? `Desativar "${equip.name}"? Ele deixará de gerar ordens preventivas e alertas IoT, e não poderá receber novas ordens de serviço.`
      : `Reativar "${equip.name}"?`;
    if (!confirm(mensagem)) return;

    setAlterandoStatusId(equip.id_equipamento);
    try {
      const atualizado = await equipamentosAPI.atualizarEquipamento(
        equip.id_equipamento,
        { status: desativar ? "inativo" : "ativo" },
      );
      // Atualiza só a linha alterada: recarregar a lista refaria as buscas de
      // manutenção e IoT de todos os equipamentos.
      setEquipamentos((prev) =>
        prev.map((e) =>
          e.id_equipamento === atualizado.id_equipamento
            ? {
                ...e,
                status: equipamentosAPI.mapStatusBackendParaUI(
                  atualizado.status,
                ),
                statusBackend: atualizado.status,
              }
            : e,
        ),
      );
    } catch (e) {
      // Ex.: reativar equipamento de setor inativo devolve 400 explicando o motivo.
      const detail = e?.response?.data;
      alert(
        detail && typeof detail === "object"
          ? Object.values(detail).flat().join(" ")
          : `Erro ao ${desativar ? "desativar" : "reativar"} equipamento.`,
      );
    } finally {
      setAlterandoStatusId(null);
    }
  }

  // ─── Handlers tipo de equipamento ──────────────────────────────────────────

  function abrirModalTipo() {
    setFormTipo({
      nome: "",
      descricao: "",
    });
    setErroTipo(null);
    setShowTypeModal(true);
  }

  function fecharModalTipo() {
    setShowTypeModal(false);
    setFormTipo({
      nome: "",
      descricao: "",
    });
    setErroTipo(null);
  }

  async function handleCadastrarTipo() {
    setErroTipo(null);

    if (!formTipo.nome.trim()) {
      return setErroTipo("Nome do tipo é obrigatório.");
    }

    setSalvandoTipo(true);
    try {
      const payload = {
        nome: formTipo.nome.trim(),
        descricao: formTipo.descricao.trim(),
      };
      await equipamentosAPI.criarTipo(payload);
      fecharModalTipo();
      // Recarrega equipamentos para atualizar dropdown de tipos
      await carregarEquipamentos();
    } catch (e) {
      const detail = e?.response?.data;
      if (detail && typeof detail === "object") {
        const msgs = Object.values(detail).flat().join(" ");
        setErroTipo(msgs);
      } else {
        setErroTipo("Erro ao cadastrar tipo. Tente novamente.");
      }
    } finally {
      setSalvandoTipo(false);
    }
  }

  // ─── Filtros equipamentos ────────────────────────────────────────────────

  const filtered = equipamentos.filter(
    (e) =>
      (filterStatus === "all" || e.status === filterStatus) &&
      (e.name.toLowerCase().includes(search.toLowerCase()) ||
        e.id.toLowerCase().includes(search.toLowerCase())),
  );

  const statusColor = (s) =>
    s === "Operacional" ? "green" : s === "Em Manutenção" ? "amber" : "red";

  // Setor inativo ou que o usuário não gere não recebe equipamento; na
  // edição, o setor atual continua na lista.
  const setoresDisponiveis = setores.filter(
    (s) =>
      String(s.id_setor) === formEquip.id_setor ||
      (s.ativo !== false && setoresGeridos.includes(s.id_setor)),
  );

  // ─── Seleção em lote (desativar / reativar) ───────────────────────────────

  const selecao = useSelecaoEmLote(filtered, (e) => e.id_equipamento);

  async function alterarStatusEmLote(ativo) {
    const status = ativo ? "ativo" : "inativo";
    const ids = selecao.ids;
    await equipamentosAPI.alterarStatusEquipamentosEmLote(ids, status);
    // Atualiza só as linhas alteradas, como na ação individual.
    setEquipamentos((prev) =>
      prev.map((e) =>
        ids.includes(e.id_equipamento)
          ? {
              ...e,
              status: equipamentosAPI.mapStatusBackendParaUI(status),
              statusBackend: status,
            }
          : e,
      ),
    );
  }

  // ─── Render ────────────────────────────────────────────────────────────────

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 8,
        }}
      >
        <div>
          <h2
            style={{
              margin: 0,
              fontSize: "1.4rem", letterSpacing: "-0.02em",
              fontWeight: 700,
              color: C.gray900,
            }}
          >
            Inventário
          </h2>
          <p
            style={{ margin: "4px 0 0", fontSize: "0.85rem", color: C.gray500 }}
          >
            {loadingEquipamentos
              ? "Carregando..."
              : `${filtered.length} equipamentos encontrados`}
          </p>
        </div>
        {gere && (
          <div style={{ display: "flex", gap: 8 }}>
            {souAdmin && (
              <Btn variant="ghost" onClick={abrirModalSetor} icon="sector">
                Cadastrar Setor
              </Btn>
            )}
            <Btn variant="ghost" onClick={abrirModalTipo} icon="plus">
              Cadastrar Tipo
            </Btn>
            <Btn onClick={abrirModalEquip} icon="plus">
              Cadastrar Equipamento
            </Btn>
          </div>
        )}
      </div>

      {aviso && (
        <div
          role="status"
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
            padding: "0.7rem 1rem",
            background: C.greenLight,
            border: "1px solid #bbf7d0",
            borderRadius: 8,
            color: C.greenDark,
            fontSize: "0.82rem",
          }}
        >
          <span>{aviso}</span>
          <button
            type="button"
            onClick={() => setAviso(null)}
            aria-label="Fechar aviso"
            style={{ border: "none", background: "none", cursor: "pointer", color: "inherit", fontSize: "1rem" }}
          >
            ×
          </button>
        </div>
      )}

      {erroEquipamentos && (
        <div
          style={{
            padding: "0.75rem 1rem",
            background: C.redLight,
            border: "1px solid #fecaca",
            borderRadius: 8,
            color: C.red,
            fontSize: "0.85rem",
          }}
        >
          {erroEquipamentos}
        </div>
      )}

      {/* Filters */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <div style={{ flex: 1, minWidth: 200, position: "relative" }}>
          <span
            style={{
              position: "absolute",
              left: 10,
              top: "50%",
              transform: "translateY(-50%)",
              color: C.gray400,
            }}
          >
            <Ico name="search" size={14} />
          </span>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar equipamento..."
            style={{
              width: "100%",
              padding: "0.55rem 0.85rem 0.55rem 32px",
              border: `1px solid ${C.gray200}`,
              borderRadius: 8,
              fontSize: "0.82rem",
              outline: "none",
            }}
          />
        </div>
        {["all", "Operacional", "Em Manutenção", "Inativo"].map((s) => (
          <button
            key={s}
            onClick={() => setFilterStatus(s)}
            style={{
              padding: "0.5rem 1rem",
              fontSize: "0.78rem",
              fontWeight: 500,
              border: `1px solid ${filterStatus === s ? C.blue : C.gray200}`,
              background: filterStatus === s ? C.blueLight : C.white,
              color: filterStatus === s ? C.blue : C.gray500,
              borderRadius: 8,
              cursor: "pointer",
            }}
          >
            {s === "all" ? "Todos" : s}
          </button>
        ))}
      </div>

      {/* IoT Legend */}
      {!loadingEquipamentos && !erroEquipamentos && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "0.6rem 0.85rem",
            background: "linear-gradient(135deg, #f5f9ff 0%, #ecf3ff 100%)",
                border: "1px solid #d6e3fd",
            borderRadius: 8,
            width: "fit-content",
          }}
        >
          <IoTBadge />
          <span style={{ fontSize: "0.75rem", color: C.gray500 }}>
            Equipamentos com esta flag possuem monitoramento IoT — passe o mouse
            para ver os dados ao vivo
          </span>
        </div>
      )}

      {/* Loading State */}
      {loadingEquipamentos && (
        <div
          style={{
            padding: "2rem",
            textAlign: "center",
            color: C.gray400,
            fontSize: "0.85rem",
          }}
        >
          Carregando equipamentos...
        </div>
      )}

      {gere && (
        <AcoesEmLote
          quantidade={selecao.ids.length}
          rotulo={{ singular: "equipamento", plural: "equipamentos" }}
          impactoDesativar="deixarão de gerar ordens preventivas e alertas IoT e não poderão receber novas ordens de serviço. Equipamento com OS em aberto não pode ser desativado."
          onAlterar={alterarStatusEmLote}
          onLimpar={selecao.limpar}
        />
      )}

      {/* Equipment Table */}
      {!loadingEquipamentos && !erroEquipamentos && (
        <div
          style={{
            background: C.white,
            border: `1px solid ${C.gray200}`,
            borderRadius: 12,
            boxShadow: C.shadowCard,
          }}
        >
          <table
            style={{
              width: "100%",
              borderCollapse: "collapse",
              fontSize: "0.82rem",
            }}
          >
            <thead>
              <tr style={{ background: C.gray50 }}>
                {gere && (
                  <th
                    style={{
                      width: 36,
                      padding: "0.65rem 0 0.65rem 1rem",
                      borderBottom: `1px solid ${C.gray200}`,
                    }}
                  >
                    <Checkbox
                      checked={selecao.todos}
                      indeterminado={selecao.parcial}
                      onChange={selecao.alternarTodos}
                      disabled={selecao.nenhumSelecionavel}
                      aria-label="Selecionar todos os equipamentos exibidos"
                      title="Selecionar todos os exibidos (respeita a busca e o filtro)"
                    />
                  </th>
                )}
                {[
                  "ID",
                  "Equipamento",
                  "Setor",
                  "Tipo",
                  "Status",
                  "IoT",
                  "Última Manut.",
                  "Próx. Manut.",
                  "Ações",
                ].map((h) => (
                  <th
                    key={h}
                    style={{
                      padding: "0.65rem 1rem",
                      textAlign: "left",
                      color: C.gray500,
                      fontWeight: 600,
                      fontSize: "0.7rem",
                      letterSpacing: "0.05em",
                      borderBottom: `1px solid ${C.gray200}`,
                    }}
                  >
                    {h.toUpperCase()}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.map((eq, i) => (
                <tr
                  key={eq.id}
                  style={{
                    borderBottom:
                      i < filtered.length - 1
                        ? `1px solid ${C.gray100}`
                        : "none",
                  }}
                >
                  {gere && (
                    <td style={{ padding: "0.75rem 0 0.75rem 1rem" }}>
                      <Checkbox
                        checked={selecao.marcado(eq.id_equipamento)}
                        onChange={() => selecao.alternar(eq.id_equipamento)}
                        aria-label={`Selecionar ${eq.name}`}
                      />
                    </td>
                  )}
                  <td
                    style={{
                      padding: "0.75rem 1rem",
                      color: C.gray500,
                      fontFamily: "monospace",
                      fontSize: "0.78rem",
                    }}
                  >
                    {eq.id}
                  </td>
                  <td style={{ padding: "0.75rem 1rem" }}>
                    <EquipmentTooltip equip={eq} />
                  </td>
                  <td style={{ padding: "0.75rem 1rem", color: C.gray500 }}>
                    {eq.setor}
                  </td>
                  <td style={{ padding: "0.75rem 1rem", color: C.gray500 }}>
                    {eq.tipo}
                  </td>
                  <td style={{ padding: "0.75rem 1rem" }}>
                    <Badge color={statusColor(eq.status)}>{eq.status}</Badge>
                  </td>
                  <td style={{ padding: "0.75rem 1rem" }}>
                    {eq.iot ? (
                      <IoTBadge />
                    ) : (
                      <span style={{ color: C.gray300, fontSize: "0.72rem" }}>
                        —
                      </span>
                    )}
                  </td>
                  <td
                    style={{
                      padding: "0.75rem 1rem",
                      color: C.gray400,
                      fontSize: "0.75rem",
                    }}
                  >
                    {eq.lastMaint}
                  </td>
                  <td style={{ padding: "0.75rem 1rem" }}>
                    <PrazoManutencao
                      iso={eq.nextMaintISO}
                      inativo={eq.statusBackend === "inativo"}
                    />
                  </td>
                  <td style={{ padding: "0.75rem 1rem" }}>
                    <div
                      style={{ display: "flex", gap: 6, whiteSpace: "nowrap" }}
                    >
                      <Btn
                        size="sm"
                        variant="ghost"
                        icon="eye"
                        onClick={() => setSelectedEquip(eq)}
                      >
                        Ver
                      </Btn>
                      {gere && (
                        <Btn
                          size="sm"
                          variant="ghost"
                          icon="calendar"
                          onClick={() =>
                            setAgendar({ open: true, idEquipamento: eq.id_equipamento, plano: null })
                          }
                          disabled={eq.statusBackend === "inativo" || !eq.id_setor}
                          title={
                            eq.statusBackend === "inativo"
                              ? "Equipamento inativo não gera OS automática"
                              : !eq.id_setor
                                ? "Equipamento sem setor não pode ser agendado"
                                : "Agendar manutenção preventiva"
                          }
                        >
                          Agendar
                        </Btn>
                      )}
                      {gere && (
                        <Btn
                          size="sm"
                          variant="ghost"
                          icon="edit"
                          onClick={() => abrirModalEditarEquip(eq)}
                        >
                          Editar
                        </Btn>
                      )}
                      {gere && (
                        <Btn
                          size="sm"
                          variant={
                            eq.statusBackend === "inativo"
                              ? "secondary"
                              : "ghost"
                          }
                          icon="power"
                          onClick={() => handleAlternarAtivo(eq)}
                          disabled={alterandoStatusId === eq.id_equipamento}
                        >
                          {eq.statusBackend === "inativo"
                            ? "Reativar"
                            : "Desativar"}
                        </Btn>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Equipment Detail Modal */}
      <Modal
        open={!!selectedEquip}
        onClose={() => setSelectedEquip(null)}
        title={selectedEquip?.name}
        width={600}
      >
        {selectedEquip && (
          <div
            style={{ display: "flex", flexDirection: "column", gap: "1rem" }}
          >
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "1fr 1fr",
                gap: 8,
              }}
            >
              {[
                ["ID", selectedEquip.id],
                ["Tipo", selectedEquip.tipo],
                ["Setor", selectedEquip.setor],
                ["Status", selectedEquip.status],
                ["Última manutenção", selectedEquip.lastMaint],
                ["Próxima manutenção", selectedEquip.nextMaint],
              ].map(([k, v]) => (
                <div
                  key={k}
                  style={{
                    padding: "0.65rem 0.85rem",
                    background: C.gray50,
                    borderRadius: 8,
                  }}
                >
                  <div
                    style={{
                      fontSize: "0.68rem",
                      fontWeight: 600,
                      color: C.gray400,
                      letterSpacing: "0.05em",
                      marginBottom: 2,
                    }}
                  >
                    {k.toUpperCase()}
                  </div>
                  <div
                    style={{
                      fontSize: "0.85rem",
                      fontWeight: 500,
                      color: C.gray800,
                    }}
                  >
                    {v}
                  </div>
                </div>
              ))}
            </div>
            <PlanosDoEquipamento
              key={`${selectedEquip.id_equipamento}-${versaoPlanos}`}
              idEquipamento={selectedEquip.id_equipamento}
              podeAgendar={selectedEquip.statusBackend !== "inativo" && Boolean(selectedEquip.id_setor)}
              onAgendar={
                gere
                  ? () =>
                      setAgendar({
                        open: true,
                        idEquipamento: selectedEquip.id_equipamento,
                        plano: null,
                      })
                  : undefined
              }
              onEditar={
                gere
                  ? (plano) => setAgendar({ open: true, idEquipamento: null, plano })
                  : undefined
              }
            />
            {selectedEquip.iot && (
              <div
                style={{
                  background: "linear-gradient(135deg, #f5f9ff 0%, #ecf3ff 100%)",
                border: "1px solid #d6e3fd",
                  borderRadius: 8,
                  padding: "1rem",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  <IoTBadge />
                  <span style={{ fontSize: "0.78rem", color: C.gray500 }}>
                    Monitoramento em tempo real
                  </span>
                </div>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "1fr 1fr 1fr",
                    gap: 8,
                  }}
                >
                  {[
                    ["Temperatura", selectedEquip.temp, "Normal < 80°C"],
                    [
                      "Rotação",
                      selectedEquip.rpm + " RPM",
                      "Nominal: 1450 RPM",
                    ],
                    ["Pressão", selectedEquip.pressao, "Máx: 6.0 bar"],
                  ].map(([label, val, sub]) => (
                    <div
                      key={label}
                      style={{
                        textAlign: "center",
                        padding: "0.75rem",
                        background: C.white,
                        border: "1px solid #dfe8fb",
                        borderRadius: 8,
                      }}
                    >
                      <div
                        style={{
                          fontSize: "0.7rem",
                          color: "#64748b",
                          marginBottom: 4,
                        }}
                      >
                        {label}
                      </div>
                      <div
                        style={{
                          fontSize: "1.25rem",
                          fontWeight: 700,
                          color: C.gray900,
                        }}
                      >
                        {val}
                      </div>
                      <div style={{ fontSize: "0.65rem", color: C.gray400 }}>
                        {sub}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Agendar / editar manutenção preventiva (o mesmo da aba Preventivas) */}
      <AgendarManutencaoModal
        open={agendar.open}
        plano={agendar.plano}
        idEquipamentoInicial={agendar.idEquipamento}
        equipamentos={equipamentosParaAgendar}
        tecnicos={tecnicos}
        onClose={() => setAgendar({ open: false, idEquipamento: null, plano: null })}
        onSalvo={aoSalvarAgendamento}
      />

      {/* Setor Modal */}
      <Modal
        open={showSectorModal}
        onClose={fecharModalSetor}
        title="Cadastrar Setor"
      >
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <Input
            label="Nome do setor"
            placeholder="Ex: Utilidades"
            value={nomeSetor}
            maxLength={NOME_MAX_LENGTH}
            onChange={(e) => setNomeSetor(e.target.value)}
          />
          {erroSetor && (
            <p style={{ margin: 0, fontSize: "0.78rem", color: "red" }}>
              {erroSetor}
            </p>
          )}
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <Btn
              variant="ghost"
              onClick={fecharModalSetor}
              disabled={salvandoSetor}
            >
              Cancelar
            </Btn>
            <Btn onClick={handleCadastrarSetor} disabled={salvandoSetor}>
              {salvandoSetor ? "Cadastrando..." : "Cadastrar Setor"}
            </Btn>
          </div>
        </div>
      </Modal>

      {/* Type Modal */}
      <Modal
        open={showTypeModal}
        onClose={fecharModalTipo}
        title="Cadastrar Tipo de Equipamento"
      >
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <Input
            label="Nome do tipo"
            placeholder="Ex: Bomba, Motor, Compressor..."
            value={formTipo.nome}
            maxLength={NOME_MAX_LENGTH}
            onChange={(e) => setFormTipo({ ...formTipo, nome: e.target.value })}
          />
          <div
            style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}
          >
            <label
              style={{ fontSize: "0.85rem", fontWeight: 500, color: "#374151" }}
            >
              Descrição (opcional)
            </label>
            <textarea
              placeholder="Ex: Equipamento de bombeamento centrífuga..."
              value={formTipo.descricao}
              onChange={(e) =>
                setFormTipo({ ...formTipo, descricao: e.target.value })
              }
              style={{
                padding: "0.75rem",
                border: `1px solid #e5e7eb`,
                borderRadius: 8,
                fontSize: "0.85rem",
                fontFamily: "inherit",
                resize: "vertical",
                minHeight: "80px",
              }}
            />
          </div>
          {erroTipo && (
            <p style={{ margin: 0, fontSize: "0.78rem", color: "red" }}>
              {erroTipo}
            </p>
          )}
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <Btn
              variant="ghost"
              onClick={fecharModalTipo}
              disabled={salvandoTipo}
            >
              Cancelar
            </Btn>
            <Btn onClick={handleCadastrarTipo} disabled={salvandoTipo}>
              {salvandoTipo ? "Cadastrando..." : "Cadastrar Tipo"}
            </Btn>
          </div>
        </div>
      </Modal>

      {/* Equipment Modal */}
      <Modal
        open={showEquipModal}
        onClose={fecharModalEquip}
        title={editandoEquipId ? "Editar Equipamento" : "Cadastrar Equipamento"}
        width={560}
      >
        <div
          style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}
        >
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)",
              gap: "0.85rem",
            }}
          >
            <Input
              label="Nome do equipamento"
              placeholder="Ex: Bomba A-2"
              value={formEquip.nome}
              maxLength={NOME_MAX_LENGTH}
              onChange={(e) =>
                setFormEquip({ ...formEquip, nome: e.target.value })
              }
            />
            {/* A TAG é gerada pelo backend a partir do nome e não muda depois. */}
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <Input
                label="Código / TAG"
                value={editandoEquipId ? formEquip.tag : "Gerada ao salvar"}
                readOnly
                disabled
                style={{ background: C.gray50, color: C.gray500, cursor: "not-allowed" }}
              />
              <span style={{ fontSize: "0.72rem", color: C.gray500 }}>
                {editandoEquipId
                  ? "A TAG não muda depois do cadastro."
                  : "Iniciais do nome + número sequencial (ex.: Peneira Molecular → PM-001)."}
              </span>
            </div>
          </div>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)",
              gap: "0.85rem",
            }}
          >
            <Select
              label="Tipo"
              value={formEquip.id_tipo}
              onChange={(e) =>
                setFormEquip({ ...formEquip, id_tipo: e.target.value })
              }
            >
              <option value="">Selecione o tipo...</option>
              {Object.values(tipos).map((tipo) => (
                <option key={tipo.id_tipo} value={tipo.id_tipo}>
                  {tipo.nome}
                </option>
              ))}
            </Select>
            <Select
              label="Setor"
              value={formEquip.id_setor}
              onChange={(e) =>
                setFormEquip({ ...formEquip, id_setor: e.target.value })
              }
            >
              {loadingSetores ? (
                <option>Carregando...</option>
              ) : setoresDisponiveis.length === 0 ? (
                <option>Nenhum setor ativo cadastrado</option>
              ) : (
                <>
                  <option value="">Selecione o setor...</option>
                  {setoresDisponiveis.map((s) => (
                    <option key={s.id_setor} value={s.id_setor}>
                      {s.nome}
                    </option>
                  ))}
                </>
              )}
            </Select>
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 10,
              padding: "0.75rem",
              background: C.gray50,
              borderRadius: 8,
              border: `1px solid ${C.gray200}`,
            }}
          >
            <input
              type="checkbox"
              id="iotCheck"
              checked={formEquip.tem_iot}
              onChange={(e) => {
                setFormEquip({ ...formEquip, tem_iot: e.target.checked });
              }}
              style={{ width: 16, height: 16, cursor: "pointer" }}
            />
            <label
              htmlFor="iotCheck"
              style={{
                fontSize: "0.85rem",
                color: C.gray700,
                cursor: "pointer",
              }}
            >
              Este equipamento possui monitoramento IoT
            </label>
            <IoTBadge />
          </div>
          {erroEquip && (
            <p style={{ margin: 0, fontSize: "0.78rem", color: "red" }}>
              {erroEquip}
            </p>
          )}
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <Btn
              variant="ghost"
              onClick={fecharModalEquip}
              disabled={salvandoEquip}
            >
              Cancelar
            </Btn>
            <Btn onClick={handleSalvarEquip} disabled={salvandoEquip}>
              {editandoEquipId
                ? salvandoEquip
                  ? "Salvando..."
                  : "Salvar alterações"
                : salvandoEquip
                  ? "Cadastrando..."
                  : "Cadastrar Equipamento"}
            </Btn>
          </div>
        </div>
      </Modal>
    </div>
  );
}

import api from "./api";

// ─── Usuários ───────────────────────────────────────────────────────────────

export async function getUsuarios() {
  const { data } = await api.get("/api/usuarios/");
  return data;
}

export async function getUsuarioAtual() {
  const { data } = await api.get("/api/usuarios/me/");
  return data;
}

// Ids dos setores em que o usuário pode cadastrar e alterar: todos os da
// empresa (admin), os do gestor ou nenhum (técnico e operador).
export async function getSetoresGeridos() {
  const { setores_geridos } = await getUsuarioAtual();
  return setores_geridos ?? [];
}

export async function updateProfile(payload) {
  const { data } = await api.patch("/api/usuarios/update_profile/", payload);
  return data;
}

// id_setor cria o vínculo junto com o usuário (obrigatório para o gestor).
export async function createUsuario({ nome, email, password, perfil, id_setor }) {
  const { data } = await api.post("/api/usuarios/", {
    nome,
    email,
    password,
    perfil,
    ...(id_setor ? { id_setor: Number(id_setor) } : {}),
  });
  return data;
}

// Tudo ou nada: se algum não puder ser alterado, a API devolve 400 e nada muda.
export async function alterarStatusUsuariosEmLote(ids, isActive) {
  const { data } = await api.post("/api/usuarios/status-em-lote/", {
    ids,
    is_active: isActive,
  });
  return data;
}

export async function updateUsuario(id, payload) {
  const { data } = await api.patch(`/api/usuarios/${id}/`, payload);
  return data;
}

export async function deleteUsuario(id) {
  await api.delete(`/api/usuarios/${id}/`);
}

// ─── Setores ────────────────────────────────────────────────────────────────

export async function getSetores() {
  const { data } = await api.get("/api/setores/");
  return data;
}

// ─── Associação Usuário ↔ Setor ─────────────────────────────────────────────

export async function getUsuarioSetores() {
  const { data } = await api.get("/api/usuario-setor/");
  return data;
}

export async function associarSetor(
  id_usuario,
  id_setor,
  perfil_no_setor = "operador",
) {
  const { data } = await api.post("/api/usuario-setor/", {
    id_usuario: Number(id_usuario),
    id_setor: Number(id_setor),
    perfil_no_setor,
  });
  return data;
}

export async function atualizarSetor(id_vinculo, id_setor, perfil_no_setor) {
  const { data } = await api.patch(`/api/usuario-setor/${id_vinculo}/`, {
    id_setor,
    perfil_no_setor,
  });
  return data;
}

export async function removerSetor(id_vinculo) {
  await api.delete(`/api/usuario-setor/${id_vinculo}/`);
}

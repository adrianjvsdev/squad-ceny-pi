import api from "./api";

export async function getSetores() {
  const { data } = await api.get("/api/setores/");
  return data;
}

export async function createSetor(nome) {
  const { data } = await api.post("/api/setores/", { nome });
  return data;
}

// Diagnóstico do setor por IA: { diagnostico: {...} | null, pode_gerar }.
export async function getDiagnosticoSetor(id) {
  const { data } = await api.get(`/api/setores/${id}/diagnostico-ia/`);
  return data;
}

export async function gerarDiagnosticoSetor(id) {
  const { data } = await api.post(`/api/setores/${id}/diagnostico-ia/`);
  return data;
}

export async function updateSetor(id, dados) {
  const { data } = await api.patch(`/api/setores/${id}/`, dados);
  return data;
}

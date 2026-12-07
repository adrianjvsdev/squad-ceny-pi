import api from "./api";

// Previsão de risco de falha (modelo de ML por empresa).
// estado "ativo": { modelo, previsoes }; estado "coleta": { coleta }.
export async function getPrevisoesRisco() {
  const { data } = await api.get("/api/risco/previsoes/");
  return data;
}

export const NIVEIS_RISCO = {
  alto: { label: "Alto", cor: "red" },
  medio: { label: "Médio", cor: "amber" },
  baixo: { label: "Baixo", cor: "green" },
};

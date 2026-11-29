"use client";

import { useState } from "react";

/**
 * Seleção por checkbox para ações em lote.
 *
 * A ação vale só para o que está visível: `ids` é a interseção da seleção
 * com as linhas visíveis (busca/filtro aplicados) e selecionáveis. Assim,
 * "selecionar todos" com uma busca ativa não leva junto linhas escondidas.
 *
 * visiveis       linhas exibidas na tabela
 * getId          (linha) => id
 * podeSelecionar (linha) => boolean (ex.: não deixa selecionar a si mesmo)
 */
export function useSelecaoEmLote(visiveis, getId, podeSelecionar = () => true) {
  const [marcados, setMarcados] = useState(() => new Set());

  const selecionaveis = visiveis.filter(podeSelecionar).map(getId);
  const ids = selecionaveis.filter((id) => marcados.has(id));
  const todos = selecionaveis.length > 0 && ids.length === selecionaveis.length;

  function alternar(id) {
    setMarcados((atual) => {
      const novo = new Set(atual);
      if (novo.has(id)) novo.delete(id);
      else novo.add(id);
      return novo;
    });
  }

  function alternarTodos() {
    setMarcados((atual) => {
      const novo = new Set(atual);
      for (const id of selecionaveis) {
        if (todos) novo.delete(id);
        else novo.add(id);
      }
      return novo;
    });
  }

  function limpar() {
    setMarcados(new Set());
  }

  return {
    ids,
    marcado: (id) => ids.includes(id),
    alternar,
    alternarTodos,
    todos,
    parcial: ids.length > 0 && !todos,
    nenhumSelecionavel: selecionaveis.length === 0,
    limpar,
  };
}

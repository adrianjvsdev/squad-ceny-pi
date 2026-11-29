"use client";

import { useState } from "react";
import { C } from "@/lib/constants";
import { Btn } from "@/app/components/ui";
import { ConfirmarAcaoModal } from "./ConfirmarAcaoModal";

// Barra que aparece com itens selecionados: desativar ou reativar todos de
// uma vez, sempre com confirmação. A API é tudo ou nada: se algum item não
// puder ser alterado, nada muda e o modal mostra o motivo.
//
// rotulo: { singular, plural }, ex.: { singular: "usuário", plural: "usuários" }
// impactoDesativar: texto do efeito, ex.: "perderão o acesso imediatamente."
// onAlterar(ativo): função async; recebe true para reativar e false para desativar.
export function AcoesEmLote({ quantidade, rotulo, impactoDesativar, onAlterar, onLimpar }) {
  const [confirmando, setConfirmando] = useState(null); // "desativar" | "reativar"

  if (quantidade === 0 && !confirmando) return null;

  const nome = quantidade === 1 ? rotulo.singular : rotulo.plural;
  const desativando = confirmando === "desativar";

  return (
    <>
      <div
        role="region"
        aria-label="Ações em lote"
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 8,
          padding: "0.6rem 0.9rem",
          background: C.blueLight,
          border: "1px solid #c7d7fd",
          borderRadius: 10,
          fontSize: "0.82rem",
          color: C.blueDark,
        }}
      >
        <span style={{ fontWeight: 600 }}>
          {quantidade} {nome} selecionado{quantidade === 1 ? "" : "s"}
        </span>
        <div style={{ display: "flex", gap: 6 }}>
          <Btn size="sm" variant="ghost" icon="power" onClick={() => setConfirmando("desativar")}>
            Desativar
          </Btn>
          <Btn size="sm" variant="ghost" icon="check" onClick={() => setConfirmando("reativar")}>
            Reativar
          </Btn>
          <Btn size="sm" variant="ghost" onClick={onLimpar}>
            Limpar seleção
          </Btn>
        </div>
      </div>

      <ConfirmarAcaoModal
        open={Boolean(confirmando)}
        onClose={() => setConfirmando(null)}
        titulo={`${desativando ? "Desativar" : "Reativar"} ${quantidade} ${nome}`}
        rotuloConfirmar={desativando ? "Desativar" : "Reativar"}
        variante={desativando ? "danger" : "primary"}
        onConfirmar={async () => {
          await onAlterar(!desativando);
          onLimpar();
        }}
      >
        {desativando ? (
          <>
            {quantidade === 1 ? `O ${rotulo.singular} selecionado` : `Os ${quantidade} ${rotulo.plural} selecionados`}{" "}
            {impactoDesativar}
          </>
        ) : (
          <>
            {quantidade === 1 ? `O ${rotulo.singular} selecionado volta` : `Os ${quantidade} ${rotulo.plural} selecionados voltam`}{" "}
            a ficar ativo{quantidade === 1 ? "" : "s"}.
          </>
        )}
        <p style={{ margin: "0.6rem 0 0", fontSize: "0.78rem", color: C.gray500 }}>
          Se algum não puder ser alterado, nenhum é alterado e o motivo aparece aqui.
        </p>
      </ConfirmarAcaoModal>
    </>
  );
}

"""Regras de negocio dos usuarios: alteracao de status em lote."""

from django.db import transaction

from . import escopo
from .models import Usuario

MSG_LOTE_PROPRIA_CONTA = "Você não pode incluir a sua própria conta na seleção."
MSG_LOTE_FORA_DO_ESCOPO = (
    "Fora dos usuários que você pode alterar (compartilhado com outro setor ou inexistente)."
)


class LoteInvalido(Exception):
    """Algum item do lote nao pode ser alterado: nada foi alterado.
    `erros` = [{"id", "motivo"}] para a resposta da API."""

    def __init__(self, mensagem: str, erros: list[dict]):
        super().__init__(mensagem)
        self.erros = erros


def mensagem_do_lote(rotulo_plural: str, erros: list[dict]) -> str:
    """'Nenhum <rotulo> foi alterado. <id>: <motivo> ...' (no maximo 3 motivos)."""
    detalhes = " ".join(f"{e['rotulo']}: {e['motivo']}" for e in erros[:3])
    if len(erros) > 3:
        detalhes += f" (e mais {len(erros) - 3})"
    return f"Nenhum dos {rotulo_plural} foi alterado. {detalhes}"


@transaction.atomic
def alterar_status_em_lote(quem, ids: list[int], is_active: bool) -> int:
    """Ativa ou desativa os usuarios de `ids`. Tudo ou nada: se algum nao
    estiver entre os que `quem` gere (ou for o proprio `quem`), nada muda."""
    erros = []
    if quem.pk in ids:
        erros.append({"id": quem.pk, "rotulo": quem.nome, "motivo": MSG_LOTE_PROPRIA_CONTA})

    geridos = set(
        escopo.usuarios_geridos(quem).filter(pk__in=ids).values_list("pk", flat=True)
    )
    erros += [
        {"id": i, "rotulo": f"#{i}", "motivo": MSG_LOTE_FORA_DO_ESCOPO}
        for i in ids
        if i not in geridos and i != quem.pk
    ]
    if erros:
        raise LoteInvalido(
            mensagem_do_lote("usuários", erros),
            [{"id": e["id"], "motivo": e["motivo"]} for e in erros],
        )
    return Usuario.objects.filter(pk__in=geridos).update(is_active=is_active)

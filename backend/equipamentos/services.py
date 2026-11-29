"""Regras de negocio dos equipamentos: geracao automatica da TAG e
alteracao de status em lote."""

import re
import unicodedata

from django.db import IntegrityError, transaction

from usuarios import escopo

from .models import Equipamento

# Palavras de ligacao nao entram nas iniciais ("Bomba de Vacuo" -> BV).
PALAVRAS_DE_LIGACAO = {
    "A", "AS", "O", "OS", "E", "DE", "DA", "DO", "DAS", "DOS",
    "EM", "NA", "NO", "COM", "PARA", "POR",
}
PREFIXO_PADRAO = "EQ"
DIGITOS_MINIMOS = 3
TENTATIVAS = 5


def prefixo_da_tag(nome: str) -> str:
    """Duas letras a partir do nome: iniciais das duas primeiras palavras, ou
    as duas primeiras letras quando o nome tem uma palavra so. Sem acentos,
    numeros nem pontuacao; completa com X se faltar letra."""
    sem_acento = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode()
    palavras = re.findall(r"[A-Z]+", sem_acento.upper())
    significativas = [p for p in palavras if p not in PALAVRAS_DE_LIGACAO] or palavras
    if not significativas:
        return PREFIXO_PADRAO
    if len(significativas) >= 2:
        return significativas[0][0] + significativas[1][0]
    return significativas[0][:2].ljust(2, "X")


def proxima_tag(prefixo: str) -> str:
    """Maior numero ja usado com o prefixo + 1. A TAG e unica no sistema
    inteiro, entao a sequencia e a mesma para todas as empresas."""
    padrao = re.compile(rf"^{re.escape(prefixo)}-(\d+)$")
    tags = Equipamento.objects.filter(tag__startswith=f"{prefixo}-").values_list("tag", flat=True)
    numeros = [int(m.group(1)) for m in map(padrao.match, tags) if m]
    return f"{prefixo}-{max(numeros, default=0) + 1:0{DIGITOS_MINIMOS}d}"


MSG_LOTE_FORA_DO_ESCOPO = "Fora dos equipamentos que você pode alterar."


@transaction.atomic
def alterar_status_em_lote(request, ids: list[int], status: str) -> int:
    """Ativa ou desativa os equipamentos de `ids` com as mesmas regras da
    edicao individual (EquipamentoSerializer.validate: OS em aberto, setor
    inativo). Tudo ou nada: se algum item falhar, nada muda e levanta
    LoteInvalido com o motivo de cada um."""
    # Import tardio: o serializer importa este modulo.
    from usuarios.services import LoteInvalido, mensagem_do_lote

    from .serializers import EquipamentoSerializer

    quem = request.user
    equipamentos = {
        e.pk: e
        for e in Equipamento.objects.visiveis_para(quem).filter(
            pk__in=ids, id_setor__in=escopo.setores_geridos(quem)
        )
    }
    erros, validos = [], []
    for id_equipamento in ids:
        equipamento = equipamentos.get(id_equipamento)
        if equipamento is None:
            erros.append(
                {"id": id_equipamento, "rotulo": f"#{id_equipamento}", "motivo": MSG_LOTE_FORA_DO_ESCOPO}
            )
            continue
        serializer = EquipamentoSerializer(
            equipamento, data={"status": status}, partial=True, context={"request": request}
        )
        if serializer.is_valid():
            validos.append(serializer)
        else:
            motivo = " ".join(str(m) for msgs in serializer.errors.values() for m in msgs)
            erros.append({"id": id_equipamento, "rotulo": equipamento.tag, "motivo": motivo})

    if erros:
        raise LoteInvalido(
            mensagem_do_lote("equipamentos", erros),
            [{"id": e["id"], "motivo": e["motivo"]} for e in erros],
        )
    for serializer in validos:
        serializer.save()
    return len(validos)


def criar_com_tag_automatica(**dados) -> Equipamento:
    """Cria o equipamento com a proxima TAG livre. Se dois cadastros
    simultaneos pegarem o mesmo numero, a restricao unica barra o segundo, que
    tenta o numero seguinte."""
    prefixo = prefixo_da_tag(dados.get("nome", ""))
    for _ in range(TENTATIVAS):
        try:
            with transaction.atomic():
                return Equipamento.objects.create(tag=proxima_tag(prefixo), **dados)
        except IntegrityError:
            continue
    raise ValueError("Não foi possível gerar a TAG do equipamento. Tente novamente.")

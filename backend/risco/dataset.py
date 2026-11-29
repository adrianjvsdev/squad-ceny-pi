"""
Dataset "point-in-time" do modelo de risco de falha.

Cada linha é a situação de um equipamento numa data de corte (uma por semana):
as features usam só o que já tinha acontecido antes do corte e o rótulo diz
se houve falha nos HORIZONTE_DIAS seguintes. Falha = OS corretiva não
cancelada.

A regra mais importante: nenhuma feature pode olhar para depois do corte
(vazamento de dados). Por isso tudo é calculado a partir de listas de datas
ordenadas e contagens em janelas [corte - n dias, corte), e nada usa o estado
atual do equipamento ou da OS além do que era conhecido na época.
"""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, time, timedelta

import numpy as np
from django.utils import timezone

from equipamentos.models import Equipamento
from manutencao.models import AnomaliaIoT, PlanoManutencao
from ordens_servico.models import OrdemServico

HORIZONTE_DIAS = 30
PASSO_DIAS = 7
# Primeiro corte só depois deste tempo de histórico, para as janelas de
# 90/180 dias e o ciclo das preventivas (até 90 dias) já terem dados.
AQUECIMENTO_DIAS = 90
# Valor usado quando o evento nunca aconteceu (ou foi há mais tempo que isso).
TETO_DIAS = 365

FEATURES_NUMERICAS = (
    "dias_desde_preventiva",
    "atraso_preventiva_dias",
    "preventivas_nao_feitas_180d",
    "falhas_30d",
    "falhas_90d",
    "falhas_180d",
    "dias_desde_ultima_falha",
    "anomalias_7d",
    "anomalias_30d",
    "tem_iot",
    "idade_anos",
)

Status = OrdemServico.Status
Tipo = OrdemServico.TipoManutencao


@dataclass
class HistoricoEquipamento:
    """Linha do tempo de um equipamento: listas de datas ordenadas."""

    id: int
    tag: str
    nome: str
    tipo: str
    status: str
    periodicidade: int  # do plano preventivo ativo mais frequente; None se não há plano
    entrada: datetime  # entrada em operação; None se desconhecida
    tem_iot: bool
    falhas: list  # abertura das corretivas não canceladas
    preventivas: list  # conclusão (data_fim) das preventivas concluídas
    preventivas_nao_feitas: list  # abertura das preventivas canceladas
    anomalias: list  # detecção das anomalias IoT


@dataclass
class Dataset:
    features: list
    X: np.ndarray
    y: np.ndarray  # None no dataset de previsão
    datas: list  # data de corte de cada linha
    historicos: list  # HistoricoEquipamento de cada linha


def carregar_historico(empresa):
    """Linhas do tempo dos equipamentos da empresa, lidas do banco."""
    equipamentos = list(
        Equipamento.objects.filter(id_setor__id_empresa=empresa).select_related("id_tipo")
    )
    ids = [e.id_equipamento for e in equipamentos]

    periodicidade = {}
    for plano in PlanoManutencao.objects.filter(
        id_equipamento__in=ids, tipo=PlanoManutencao.Tipo.PREVENTIVA, ativo=True
    ).values("id_equipamento_id", "periodicidade_dias"):
        atual = periodicidade.get(plano["id_equipamento_id"])
        dias = plano["periodicidade_dias"]
        periodicidade[plano["id_equipamento_id"]] = dias if atual is None else min(atual, dias)

    eventos = {i: {"falhas": [], "preventivas": [], "nao_feitas": [], "anomalias": []} for i in ids}
    for os_ in OrdemServico.objects.filter(id_equipamento__in=ids).values(
        "id_equipamento_id", "tipo_manutencao", "status", "data_abertura", "data_fim"
    ):
        listas = eventos[os_["id_equipamento_id"]]
        if os_["tipo_manutencao"] == Tipo.CORRETIVA and os_["status"] != Status.CANCELADA:
            listas["falhas"].append(os_["data_abertura"])
        elif os_["tipo_manutencao"] == Tipo.PREVENTIVA:
            if os_["status"] == Status.CONCLUIDA and os_["data_fim"]:
                listas["preventivas"].append(os_["data_fim"])
            elif os_["status"] == Status.CANCELADA:
                listas["nao_feitas"].append(os_["data_abertura"])
    for anomalia in AnomaliaIoT.objects.filter(equipamento_id__in=ids).values(
        "equipamento_id", "detectada_em"
    ):
        eventos[anomalia["equipamento_id"]]["anomalias"].append(anomalia["detectada_em"])

    historicos = []
    for e in equipamentos:
        listas = eventos[e.id_equipamento]
        historicos.append(
            HistoricoEquipamento(
                id=e.id_equipamento,
                tag=e.tag,
                nome=e.nome,
                tipo=e.id_tipo.nome if e.id_tipo else "Sem tipo",
                status=e.status,
                periodicidade=periodicidade.get(e.id_equipamento),
                entrada=e.data_entrada_operacao,
                tem_iot=e.tem_iot,
                falhas=sorted(listas["falhas"]),
                preventivas=sorted(listas["preventivas"]),
                preventivas_nao_feitas=sorted(listas["nao_feitas"]),
                anomalias=sorted(listas["anomalias"]),
            )
        )
    return historicos


def inicio_dos_dados(historicos):
    """Primeiro evento registrado (falha, preventiva ou anomalia); None se não há."""
    primeiros = [
        lista[0]
        for h in historicos
        for lista in (h.falhas, h.preventivas, h.preventivas_nao_feitas, h.anomalias)
        if lista
    ]
    return min(primeiros) if primeiros else None


def tipos_de(historicos):
    return sorted({h.tipo for h in historicos})


def nomes_das_features(tipos):
    return list(FEATURES_NUMERICAS) + [f"tipo={t}" for t in tipos]


# ─── Cálculo das features ───────────────────────────────────────────────────


def _contar(datas, de, ate):
    """Quantos eventos em [de, ate)."""
    return bisect_left(datas, ate) - bisect_left(datas, de)


def _ultimo_antes(datas, corte):
    i = bisect_left(datas, corte)
    return datas[i - 1] if i else None


def _dias(de, ate):
    return min((ate - de).total_seconds() / 86400, TETO_DIAS)


def features_em(h, corte, tipos, inicio):
    """Features do equipamento no instante `corte`, só com eventos anteriores a ele.

    `inicio` é o começo do histórico: sem preventiva registrada, contamos os
    dias desde ali (um limite inferior, não um valor inventado)."""
    ultima_preventiva = _ultimo_antes(h.preventivas, corte) or inicio
    dias_preventiva = _dias(ultima_preventiva, corte)
    atraso = max(0.0, dias_preventiva - h.periodicidade) if h.periodicidade else 0.0
    ultima_falha = _ultimo_antes(h.falhas, corte)

    def janela(datas, dias):
        return _contar(datas, corte - timedelta(days=dias), corte)

    valores = [
        dias_preventiva,
        atraso,
        janela(h.preventivas_nao_feitas, 180),
        janela(h.falhas, 30),
        janela(h.falhas, 90),
        janela(h.falhas, 180),
        _dias(ultima_falha, corte) if ultima_falha else TETO_DIAS,
        janela(h.anomalias, 7),
        janela(h.anomalias, 30),
        1.0 if h.tem_iot else 0.0,
        (corte - h.entrada).days / 365 if h.entrada else 0.0,
    ]
    return valores + [1.0 if h.tipo == t else 0.0 for t in tipos]


def rotulo_em(h, corte, horizonte=HORIZONTE_DIAS):
    """1 se houve falha em [corte, corte + horizonte)."""
    return int(_contar(h.falhas, corte, corte + timedelta(days=horizonte)) > 0)


def _corte_do_dia(dia):
    return timezone.make_aware(datetime.combine(dia, time.min))


# ─── Montagem dos datasets ──────────────────────────────────────────────────


def datas_de_corte(inicio, hoje, horizonte=HORIZONTE_DIAS):
    """Um corte por semana, do fim do aquecimento até o último corte cujo
    horizonte já terminou (o rótulo precisa estar completamente observado)."""
    if inicio is None:
        return []
    dia = timezone.localtime(inicio).date() + timedelta(days=AQUECIMENTO_DIAS)
    ultimo = hoje - timedelta(days=horizonte)
    datas = []
    while dia <= ultimo:
        datas.append(dia)
        dia += timedelta(days=PASSO_DIAS)
    return datas


def montar_dataset_treino(historicos, hoje, horizonte=HORIZONTE_DIAS):
    inicio = inicio_dos_dados(historicos)
    tipos = tipos_de(historicos)
    linhas, rotulos, datas, donos = [], [], [], []
    for dia in datas_de_corte(inicio, hoje, horizonte):
        corte = _corte_do_dia(dia)
        for h in historicos:
            if h.entrada is not None and h.entrada > corte:
                continue  # ainda não estava em operação
            linhas.append(features_em(h, corte, tipos, inicio))
            rotulos.append(rotulo_em(h, corte, horizonte))
            datas.append(dia)
            donos.append(h)
    return Dataset(
        features=nomes_das_features(tipos),
        X=np.array(linhas, dtype=float).reshape(len(linhas), -1),
        y=np.array(rotulos, dtype=int),
        datas=datas,
        historicos=donos,
    )


def montar_dataset_previsao(historicos, agora, tipos):
    """Uma linha por equipamento não inativo, com a situação de agora.
    `tipos` vem do modelo treinado, para as colunas baterem."""
    inicio = inicio_dos_dados(historicos) or agora
    ativos = [h for h in historicos if h.status != Equipamento.Status.INATIVO]
    linhas = [features_em(h, agora, tipos, inicio) for h in ativos]
    return Dataset(
        features=nomes_das_features(tipos),
        X=np.array(linhas, dtype=float).reshape(len(linhas), -1),
        y=None,
        datas=[timezone.localtime(agora).date()] * len(ativos),
        historicos=ativos,
    )


def situacao_dos_dados(historicos, hoje, min_falhas, min_dias):
    """Quanto histórico a empresa tem e quanto falta para treinar (modo coleta)."""
    inicio = inicio_dos_dados(historicos)
    dias = (hoje - timezone.localtime(inicio).date()).days if inicio else 0
    falhas = sum(len(h.falhas) for h in historicos)
    return {
        "falhas": falhas,
        "min_falhas": min_falhas,
        "dias_historico": dias,
        "min_dias": min_dias,
        "equipamentos": len(historicos),
        "suficiente": falhas >= min_falhas and dias >= min_dias,
    }

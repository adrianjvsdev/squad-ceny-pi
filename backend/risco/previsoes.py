"""
Previsões de risco prontas para a tela: nível, fator principal e o cartão do
modelo. O treino e a avaliação ficam em treino.py; aqui só se usa o modelo salvo.

Nível (baixo, médio, alto) em vez da porcentagem exata: o modelo é "confiante
demais" nas pontas (quando prevê 60%, falham ~46%), então a ordem e a faixa
são confiáveis, o número exato não. As faixas são relativas à taxa de falha da
própria empresa, porque cada empresa tem o seu modelo e a sua realidade:
- alto: pelo menos 1,5x a taxa média;
- baixo: menos da metade da taxa média;
- médio: o resto.

Fator principal (o "por quê"): para cada grupo de features, quanto o risco
cairia se aquele grupo estivesse na média da frota. O grupo que mais derruba o
risco é o que mais o empurra para cima. Funciona igual para os três modelos
candidatos (não depende de coeficientes).
"""

from django.utils import timezone

from . import dataset as ds
from . import sintetico, treino

FATOR_ALTO = 1.5
FATOR_BAIXO = 0.5
# Abaixo disso (em pontos de probabilidade) nenhum grupo se destaca.
CONTRIBUICAO_MINIMA = 0.02


def nivel(probabilidade, taxa_base):
    if probabilidade >= taxa_base * FATOR_ALTO:
        return "alto"
    if probabilidade < taxa_base * FATOR_BAIXO:
        return "baixo"
    return "medio"


def _contribuicoes(modelo, X, features):
    """Por linha: {grupo: queda da probabilidade com o grupo na média da frota}."""
    base = modelo.predict_proba(X)[:, 1]
    media = X.mean(axis=0)
    por_grupo = {}
    for grupo in treino.GRUPOS:
        colunas = treino._colunas_do_grupo(grupo, features)
        if not colunas:
            continue
        neutro = X.copy()
        neutro[:, colunas] = media[colunas]
        por_grupo[grupo] = base - modelo.predict_proba(neutro)[:, 1]
    return [
        {grupo: float(valores[i]) for grupo, valores in por_grupo.items()}
        for i in range(len(X))
    ]


def _detalhe(grupo, valores, historico):
    """Frase curta com o dado concreto por trás do fator."""
    if grupo == "preventiva":
        if valores["atraso_preventiva_dias"] >= 1:
            return f"Preventiva atrasada há {valores['atraso_preventiva_dias']:.0f} dias"
        if valores["preventivas_nao_feitas_180d"]:
            n = int(valores["preventivas_nao_feitas_180d"])
            return f"{n} preventiva{'s' if n > 1 else ''} não feita{'s' if n > 1 else ''} em 180 dias"
        return f"{valores['dias_desde_preventiva']:.0f} dias desde a última preventiva"
    if grupo == "historico_falhas":
        n = int(valores["falhas_90d"])
        if n:
            return f"{n} falha{'s' if n > 1 else ''} nos últimos 90 dias"
        if valores["dias_desde_ultima_falha"] >= ds.TETO_DIAS:
            return "Nenhuma falha no último ano"
        return f"Última falha há {valores['dias_desde_ultima_falha']:.0f} dias"
    if grupo == "anomalias_iot":
        if not historico.tem_iot:
            return "Sem monitoramento IoT"
        n = int(valores["anomalias_30d"])
        return f"{n} anomalia{'s' if n != 1 else ''} IoT nos últimos 30 dias"
    if grupo == "idade":
        return f"{valores['idade_anos']:.0f} anos em operação"
    if grupo == "tipo":
        return f"{historico.tipo} costuma falhar mais que a média"
    return None


def _cartao_do_modelo(relatorio, empresa):
    avaliacao = relatorio["avaliacao"]
    escolhido = relatorio["escolhido"]
    return {
        "algoritmo": escolhido,
        "algoritmo_nome": treino.NOMES_MODELOS[escolhido],
        "treinado_em": relatorio["treinado_em"],
        "metricas": avaliacao[escolhido],
        "referencia": avaliacao["referencia"],
        "supera_referencia": relatorio["supera_referencia"],
        "taxa_base": relatorio["taxa_base_avaliacao"],
        "periodo_avaliacao": relatorio["periodo_avaliacao"],
        "importancias": relatorio["importancias"],
        "dados_sinteticos": empresa.cnpj == sintetico.EMPRESA_CNPJ,
    }


def resumo(empresa, agora=None):
    """Tudo o que a tela precisa. `estado` é "ativo" (há modelo) ou "coleta"."""
    agora = agora or timezone.now()
    historicos = ds.carregar_historico(empresa)
    artefato = treino.carregar(empresa)
    if artefato is None:
        return {
            "estado": "coleta",
            "horizonte_dias": ds.HORIZONTE_DIAS,
            "coleta": ds.situacao_dos_dados(
                historicos, timezone.localtime(agora).date(), treino.MIN_FALHAS, treino.MIN_DIAS
            ),
        }

    relatorio = artefato["relatorio"]
    taxa_base = relatorio["taxa_base_avaliacao"]
    dados = ds.montar_dataset_previsao(historicos, agora, artefato["tipos"])
    previsoes = []
    if len(dados.historicos):
        modelo = artefato["modelo"]
        probabilidades = modelo.predict_proba(dados.X)[:, 1]
        contribuicoes = _contribuicoes(modelo, dados.X, dados.features)
        for h, linha, p, contrib in zip(dados.historicos, dados.X, probabilidades, contribuicoes):
            grupo, peso = max(contrib.items(), key=lambda item: item[1])
            valores = dict(zip(dados.features, linha))
            fator = None
            if peso >= CONTRIBUICAO_MINIMA:
                fator = {
                    "grupo": grupo,
                    "nome": treino.GRUPOS[grupo][0],
                    "detalhe": _detalhe(grupo, valores, h),
                }
            previsoes.append(
                {
                    "id_equipamento": h.id,
                    "probabilidade": round(float(p), 3),
                    "nivel": nivel(p, taxa_base),
                    "fator_principal": fator,
                }
            )
        previsoes.sort(key=lambda item: item["probabilidade"], reverse=True)

    return {
        "estado": "ativo",
        "horizonte_dias": relatorio["horizonte_dias"],
        "modelo": _cartao_do_modelo(relatorio, empresa),
        "previsoes": previsoes,
    }

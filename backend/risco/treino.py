"""
Treino, avaliação e uso do modelo de risco de falha (um modelo por empresa).

Boas práticas aplicadas:
- Validação temporal em janelas sucessivas (walk-forward): a metade mais
  recente do histórico vira N_DOBRAS janelas de teste; cada uma é prevista
  por um modelo treinado só com o que veio antes, com um intervalo (embargo)
  do tamanho do horizonte para o rótulo do treino não enxergar o teste.
  Uma janela só depende demais da sorte dela (um trimestre calmo faz todo
  modelo parecer pessimista); a média de várias é mais confiável.
- Referência simples: um modelo que só olha "quantas falhas teve nos últimos
  180 dias". O modelo escolhido precisa superá-la para valer a pena.
- Métricas de probabilidade e de ordenação (Brier, ROC-AUC, PR-AUC e acerto
  no top 5), não acurácia: como a maioria das semanas não tem falha, dizer
  sempre "não falha" já acerta a maior parte.
- Calibração conferida por faixas: "30% de risco" deve falhar ~3 em 10.
- Importância por permutação de GRUPOS de features, na média das janelas de
  teste. Features correlacionadas (atraso da preventiva, dias desde a
  preventiva, preventivas não feitas) se "cobrem": embaralhando uma só, o
  modelo ainda recebe a informação pelas outras e todas parecem inúteis.
  Embaralhar o grupo inteiro mede o que o assunto realmente vale.

O escolhido é o de menor Brier no teste, inclusive se for a referência:
nesse caso o relatório mostra que o modelo não compensou.
"""

import json
from datetime import timedelta
from pathlib import Path

import joblib
import numpy as np
from django.conf import settings
from django.utils import timezone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import dataset as ds

MIN_FALHAS = 30
# Aquecimento (90) + horizonte (30) + semanas suficientes para as dobras.
MIN_DIAS = 180
N_DOBRAS = 4
FRACAO_AVALIACAO = 0.5
TOP_K = 5
FAIXAS_CALIBRACAO = (0.0, 0.1, 0.2, 0.4, 1.0)
VERSAO = 1

NOMES_MODELOS = {
    "referencia": "Referência (falhas em 180 dias)",
    "regressao_logistica": "Regressão logística",
    "random_forest": "Random Forest",
}

# Grupos de features para a importância (e, depois, para explicar na tela).
GRUPOS = {
    "preventiva": (
        "Preventivas (atraso e não feitas)",
        ("dias_desde_preventiva", "atraso_preventiva_dias", "preventivas_nao_feitas_180d"),
    ),
    "historico_falhas": (
        "Histórico de falhas",
        ("falhas_30d", "falhas_90d", "falhas_180d", "dias_desde_ultima_falha"),
    ),
    "anomalias_iot": ("Anomalias IoT", ("anomalias_7d", "anomalias_30d", "tem_iot")),
    "idade": ("Idade do equipamento", ("idade_anos",)),
    "tipo": ("Tipo de equipamento", ()),  # as colunas tipo=*, resolvidas em _colunas_do_grupo
}
N_REPETICOES = 10


class DadosInsuficientes(Exception):
    def __init__(self, situacao, motivo=None):
        self.situacao = situacao
        super().__init__(motivo or "Histórico insuficiente para treinar o modelo.")


def _candidatos(features, seed):
    coluna_ref = features.index("falhas_180d")
    return {
        "referencia": make_pipeline(
            ColumnTransformer([("falhas", "passthrough", [coluna_ref])]),
            LogisticRegression(max_iter=2000),
        ),
        "regressao_logistica": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "random_forest": RandomForestClassifier(
            n_estimators=300, min_samples_leaf=5, random_state=seed, n_jobs=1
        ),
    }


def _acerto_top_k(y, p, datas, k=TOP_K):
    """Média, por data de corte, da fração dos k de maior risco que falharam."""
    por_data = {}
    for i, dia in enumerate(datas):
        por_data.setdefault(dia, []).append(i)
    acertos = []
    for indices in por_data.values():
        top = sorted(indices, key=lambda i: p[i], reverse=True)[:k]
        acertos.append(float(np.mean(y[top])))
    return float(np.mean(acertos))


def _metricas(y, p, datas):
    return {
        "roc_auc": round(float(roc_auc_score(y, p)), 3),
        "pr_auc": round(float(average_precision_score(y, p)), 3),
        "brier": round(float(brier_score_loss(y, p)), 4),
        "acerto_top_k": round(_acerto_top_k(y, p, datas), 3),
    }


def _calibracao(y, p):
    faixas = []
    for de, ate in zip(FAIXAS_CALIBRACAO, FAIXAS_CALIBRACAO[1:]):
        dentro = (p >= de) & ((p < ate) if ate < 1 else (p <= ate))
        if dentro.any():
            faixas.append(
                {
                    "faixa": f"{de:.0%}–{ate:.0%}",
                    "linhas": int(dentro.sum()),
                    "previsto": round(float(p[dentro].mean()), 3),
                    "observado": round(float(y[dentro].mean()), 3),
                }
            )
    return faixas


def divisoes_no_tempo(
    datas, horizonte=ds.HORIZONTE_DIAS, n_dobras=N_DOBRAS, fracao=FRACAO_AVALIACAO
):
    """Lista de (treino, teste) em índices. As datas mais recentes (`fracao`
    delas) viram `n_dobras` janelas de teste consecutivas; o treino de cada
    uma termina `horizonte` dias antes dela, para o rótulo não cobrir o teste."""
    unicas = sorted(set(datas))
    n_avaliacao = min(len(unicas), max(n_dobras, round(len(unicas) * fracao)))
    blocos = [list(b) for b in np.array_split(np.array(unicas[-n_avaliacao:]), n_dobras)]
    divisoes = []
    for bloco in blocos:
        if not bloco:
            continue
        limite_treino = bloco[0] - timedelta(days=horizonte)
        treino = [i for i, d in enumerate(datas) if d <= limite_treino]
        teste = [i for i, d in enumerate(datas) if bloco[0] <= d <= bloco[-1]]
        divisoes.append((treino, teste))
    return divisoes


def _dobra_valida(y, treino, teste):
    return len(set(y[treino])) == 2 and len(set(y[teste])) == 2


def _colunas_do_grupo(grupo, features):
    if grupo == "tipo":
        return [i for i, f in enumerate(features) if f.startswith("tipo=")]
    return [features.index(f) for f in GRUPOS[grupo][1]]


def _importancia_por_grupo(modelo, X, y, features, rng):
    """Queda média do ROC-AUC ao embaralhar todas as colunas do grupo juntas."""
    base = roc_auc_score(y, modelo.predict_proba(X)[:, 1])
    quedas = {}
    for grupo in GRUPOS:
        colunas = _colunas_do_grupo(grupo, features)
        resultados = []
        for _ in range(N_REPETICOES):
            embaralhado = X.copy()
            embaralhado[:, colunas] = X[rng.permutation(len(X))][:, colunas]
            resultados.append(base - roc_auc_score(y, modelo.predict_proba(embaralhado)[:, 1]))
        quedas[grupo] = float(np.mean(resultados))
    return quedas


def caminho_do_modelo(empresa):
    return Path(settings.RISCO_MODELOS_DIR) / f"empresa_{empresa.pk}.joblib"


def treinar(empresa, hoje=None, seed=0, salvar=True):
    """Treina, avalia e (se `salvar`) grava o modelo da empresa. Devolve o relatório."""
    hoje = hoje or timezone.localdate()
    historicos = ds.carregar_historico(empresa)
    situacao = ds.situacao_dos_dados(historicos, hoje, MIN_FALHAS, MIN_DIAS)
    if not situacao["suficiente"]:
        raise DadosInsuficientes(situacao)

    dados = ds.montar_dataset_treino(historicos, hoje)
    dobras = [d for d in divisoes_no_tempo(dados.datas) if _dobra_valida(dados.y, *d)]
    if len(dobras) < 2:
        raise DadosInsuficientes(
            situacao, "Poucas janelas de teste com exemplos de falha e de não falha."
        )

    avaliacao = {}
    fora_da_amostra = {}  # previsões de cada modelo nas janelas de teste
    for nome in NOMES_MODELOS:
        por_dobra, previstos = [], []
        for treino, teste in dobras:
            modelo = _candidatos(dados.features, seed)[nome]
            modelo.fit(dados.X[treino], dados.y[treino])
            p = modelo.predict_proba(dados.X[teste])[:, 1]
            por_dobra.append(_metricas(dados.y[teste], p, [dados.datas[i] for i in teste]))
            previstos.append(p)
        avaliacao[nome] = {
            metrica: round(float(np.mean([m[metrica] for m in por_dobra])), 4)
            for metrica in por_dobra[0]
        }
        avaliacao[nome]["roc_auc_por_dobra"] = [m["roc_auc"] for m in por_dobra]
        fora_da_amostra[nome] = np.concatenate(previstos)

    escolhido = min(avaliacao, key=lambda nome: avaliacao[nome]["brier"])
    teste_total = [i for _, teste in dobras for i in teste]
    y_avaliado = dados.y[teste_total]

    # Importância do escolhido em cada janela de teste, com o modelo daquela janela.
    rng = np.random.default_rng(seed)
    soma = dict.fromkeys(GRUPOS, 0.0)
    for treino, teste in dobras:
        modelo = _candidatos(dados.features, seed)[escolhido]
        modelo.fit(dados.X[treino], dados.y[treino])
        quedas = _importancia_por_grupo(modelo, dados.X[teste], dados.y[teste], dados.features, rng)
        for grupo, queda in quedas.items():
            soma[grupo] += queda / len(dobras)
    importancias = sorted(
        (
            {"grupo": grupo, "nome": GRUPOS[grupo][0], "queda_roc_auc": round(valor, 4)}
            for grupo, valor in soma.items()
        ),
        key=lambda item: item["queda_roc_auc"],
        reverse=True,
    )

    relatorio = {
        "versao": VERSAO,
        "empresa": empresa.pk,
        "treinado_em": timezone.now().isoformat(),
        "hoje": hoje.isoformat(),
        "horizonte_dias": ds.HORIZONTE_DIAS,
        "situacao": situacao,
        "linhas": len(dados.y),
        "dobras": len(dobras),
        "periodo_avaliacao": [
            dados.datas[teste_total[0]].isoformat(),
            dados.datas[teste_total[-1]].isoformat(),
        ],
        "taxa_base_avaliacao": round(float(y_avaliado.mean()), 3),
        "avaliacao": avaliacao,
        "escolhido": escolhido,
        "supera_referencia": (
            escolhido != "referencia"
            and avaliacao[escolhido]["roc_auc"] > avaliacao["referencia"]["roc_auc"]
        ),
        "calibracao": _calibracao(y_avaliado, fora_da_amostra[escolhido]),
        "importancias": importancias,
        "features": dados.features,
    }

    if salvar:
        # Avaliado no teste; para usar, retreina com todo o histórico rotulado.
        final = _candidatos(dados.features, seed)[escolhido]
        final.fit(dados.X, dados.y)
        caminho = caminho_do_modelo(empresa)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        tipos = [f.removeprefix("tipo=") for f in dados.features if f.startswith("tipo=")]
        joblib.dump({"modelo": final, "tipos": tipos, "relatorio": relatorio}, caminho)
        caminho.with_suffix(".json").write_text(
            json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return relatorio


def carregar(empresa):
    """Artefato salvo da empresa ({modelo, tipos, relatorio}) ou None."""
    caminho = caminho_do_modelo(empresa)
    return joblib.load(caminho) if caminho.exists() else None


def prever(empresa, agora=None):
    """Probabilidade de falha no horizonte para cada equipamento não inativo,
    da maior para a menor. None se a empresa ainda não tem modelo treinado."""
    artefato = carregar(empresa)
    if artefato is None:
        return None
    agora = agora or timezone.now()
    historicos = ds.carregar_historico(empresa)
    dados = ds.montar_dataset_previsao(historicos, agora, artefato["tipos"])
    if not len(dados.historicos):
        return []
    probabilidades = artefato["modelo"].predict_proba(dados.X)[:, 1]
    previsoes = [
        {"equipamento": h, "probabilidade": round(float(p), 3)}
        for h, p in zip(dados.historicos, probabilidades)
    ]
    return sorted(previsoes, key=lambda item: item["probabilidade"], reverse=True)

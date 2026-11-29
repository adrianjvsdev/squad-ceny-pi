import json
import shutil
import tempfile
from dataclasses import replace
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from config.testutils import BaseTestCase, criar_empresa
from empresas.models import Setor
from equipamentos.models import Equipamento
from ordens_servico.models import OrdemServico

from . import dataset as ds
from . import sintetico, treino

HOJE = date(2026, 11, 28)
AGORA = timezone.make_aware(datetime(2026, 11, 28, 15, 0))
MODELOS_DIR = tempfile.mkdtemp(prefix="modelos_risco_teste_")


def _momento(dia):
    return timezone.make_aware(datetime.combine(dia, datetime.min.time()))


class DatasetTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        sintetico.persistir(sintetico.simular(hoje=HOJE, agora=AGORA, dias=365, seed=3))
        cls.historicos = ds.carregar_historico(sintetico.empresa_sintetica())

    def test_features_nao_enxergam_o_futuro(self):
        """Apagar tudo o que veio depois do corte não pode mudar as features."""
        inicio = ds.inicio_dos_dados(self.historicos)
        tipos = ds.tipos_de(self.historicos)
        corte = _momento(HOJE - timedelta(days=150))

        def ate_o_corte(datas):
            return [d for d in datas if d < corte]

        for h in self.historicos:
            truncado = replace(
                h,
                falhas=ate_o_corte(h.falhas),
                preventivas=ate_o_corte(h.preventivas),
                preventivas_nao_feitas=ate_o_corte(h.preventivas_nao_feitas),
                anomalias=ate_o_corte(h.anomalias),
            )
            self.assertEqual(
                ds.features_em(h, corte, tipos, inicio),
                ds.features_em(truncado, corte, tipos, inicio),
                h.tag,
            )

    def test_rotulo_olha_so_o_horizonte_seguinte(self):
        h = next(h for h in self.historicos if len(h.falhas) >= 2)
        falha = h.falhas[1]
        self.assertEqual(ds.rotulo_em(h, falha - timedelta(days=29)), 1)
        self.assertEqual(ds.rotulo_em(h, falha + timedelta(seconds=1)), int(
            any(falha < f < falha + timedelta(days=30, seconds=1) for f in h.falhas)
        ))

    def test_cortes_respeitam_aquecimento_e_horizonte(self):
        inicio = ds.inicio_dos_dados(self.historicos)
        datas = ds.datas_de_corte(inicio, HOJE)
        primeiro_dia = timezone.localtime(inicio).date()
        self.assertEqual(datas[0], primeiro_dia + timedelta(days=ds.AQUECIMENTO_DIAS))
        self.assertLessEqual(datas[-1], HOJE - timedelta(days=ds.HORIZONTE_DIAS))
        self.assertTrue(all((b - a).days == ds.PASSO_DIAS for a, b in zip(datas, datas[1:])))

    def test_dataset_tem_uma_linha_por_equipamento_e_semana(self):
        dados = ds.montar_dataset_treino(self.historicos, HOJE)
        semanas = len(set(dados.datas))
        self.assertEqual(dados.X.shape, (semanas * len(self.historicos), len(dados.features)))
        self.assertEqual(len(dados.y), len(dados.datas))
        self.assertTrue(set(dados.y) <= {0, 1})


class DivisaoNoTempoTests(BaseTestCase):
    def test_treino_para_antes_do_teste_com_embargo(self):
        datas = [date(2026, 1, 1) + timedelta(days=7 * i) for i in range(40) for _ in range(3)]
        divisoes = treino.divisoes_no_tempo(datas)
        self.assertEqual(len(divisoes), treino.N_DOBRAS)
        fim_anterior = None
        for treino_idx, teste_idx in divisoes:
            ultimo_treino = max(datas[i] for i in treino_idx)
            primeiro_teste = min(datas[i] for i in teste_idx)
            self.assertLessEqual(ultimo_treino + timedelta(days=ds.HORIZONTE_DIAS), primeiro_teste)
            if fim_anterior is not None:
                self.assertGreater(primeiro_teste, fim_anterior)  # janelas não se sobrepõem
            fim_anterior = max(datas[i] for i in teste_idx)


@override_settings(RISCO_MODELOS_DIR=MODELOS_DIR)
class TreinoTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        sintetico.persistir(sintetico.simular(hoje=HOJE, agora=AGORA, dias=730, seed=42))
        cls.empresa = sintetico.empresa_sintetica()
        with override_settings(RISCO_MODELOS_DIR=MODELOS_DIR):
            cls.relatorio = treino.treinar(cls.empresa, hoje=HOJE)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MODELOS_DIR, ignore_errors=True)

    def test_avalia_os_tres_modelos_e_escolhe_pelo_brier(self):
        avaliacao = self.relatorio["avaliacao"]
        self.assertEqual(set(avaliacao), set(treino.NOMES_MODELOS))
        menor_brier = min(avaliacao, key=lambda nome: avaliacao[nome]["brier"])
        self.assertEqual(self.relatorio["escolhido"], menor_brier)
        self.assertEqual(self.relatorio["dobras"], treino.N_DOBRAS)

    def test_modelo_tem_poder_de_previsao(self):
        escolhido = self.relatorio["avaliacao"][self.relatorio["escolhido"]]
        self.assertGreater(escolhido["roc_auc"], 0.6)

    def test_redescobre_os_padroes_plantados(self):
        """Preventiva em atraso e anomalias IoT foram plantadas na simulação."""
        importancia = {i["grupo"]: i["queda_roc_auc"] for i in self.relatorio["importancias"]}
        self.assertGreater(importancia["preventiva"], 0.02)
        self.assertGreater(importancia["anomalias_iot"], 0)

    def test_salva_modelo_e_relatorio(self):
        caminho = treino.caminho_do_modelo(self.empresa)
        self.assertTrue(caminho.exists())
        relatorio = json.loads(caminho.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(relatorio["escolhido"], self.relatorio["escolhido"])

    def test_prever_ordena_os_equipamentos_por_risco(self):
        previsoes = treino.prever(self.empresa, agora=AGORA)
        self.assertEqual(len(previsoes), 30)
        probabilidades = [p["probabilidade"] for p in previsoes]
        self.assertEqual(probabilidades, sorted(probabilidades, reverse=True))
        self.assertTrue(all(0 <= p <= 1 for p in probabilidades))

    def test_comando_imprime_o_relatorio(self):
        saida = StringIO()
        call_command("treinar_modelo_risco", stdout=saida)
        texto = saida.getvalue()
        self.assertIn("Regressão logística", texto)
        self.assertIn("escolhido", texto)
        self.assertIn("Maior risco de falha", texto)


@override_settings(RISCO_MODELOS_DIR=MODELOS_DIR)
class ModoColetaTests(BaseTestCase):
    def setUp(self):
        self.empresa = criar_empresa()
        setor = Setor.objects.create(nome="S", id_empresa=self.empresa)
        equipamento = Equipamento.objects.create(tag="POUCO-01", nome="E", id_setor=setor)
        for _ in range(3):
            OrdemServico.objects.create(
                titulo="Falha", tipo_manutencao="corretiva", id_equipamento=equipamento
            )

    def test_sem_historico_suficiente_nao_treina(self):
        with self.assertRaises(treino.DadosInsuficientes) as contexto:
            treino.treinar(self.empresa)
        situacao = contexto.exception.situacao
        self.assertFalse(situacao["suficiente"])
        self.assertEqual(situacao["falhas"], 3)
        self.assertEqual(situacao["min_falhas"], treino.MIN_FALHAS)
        self.assertFalse(Path(treino.caminho_do_modelo(self.empresa)).exists())

    def test_sem_modelo_prever_devolve_none(self):
        self.assertIsNone(treino.prever(self.empresa))

    def test_comando_mostra_o_progresso_da_coleta(self):
        saida = StringIO()
        call_command("treinar_modelo_risco", "--empresa", str(self.empresa.pk), stdout=saida)
        self.assertIn("Coletando dados: 3 de 30 falhas", saida.getvalue())

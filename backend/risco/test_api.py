import shutil
import tempfile
from datetime import date, datetime

from django.test import override_settings
from django.utils import timezone

from config.testutils import BaseTestCase, criar_empresa, criar_setor, criar_usuario, vincular
from empresas.models import Setor
from equipamentos.models import Equipamento
from usuarios.models import Usuario

from . import previsoes, sintetico, treino

HOJE = date(2026, 11, 28)
AGORA = timezone.make_aware(datetime(2026, 11, 28, 15, 0))
MODELOS_DIR = tempfile.mkdtemp(prefix="modelos_risco_api_")
URL = "/api/risco/previsoes/"


class NivelTests(BaseTestCase):
    def test_faixas_relativas_a_taxa_da_empresa(self):
        # Limites em 1,5x (0,30) e 0,5x (0,10) a taxa média de falha.
        self.assertEqual(previsoes.nivel(0.31, taxa_base=0.20), "alto")
        self.assertEqual(previsoes.nivel(0.29, taxa_base=0.20), "medio")
        self.assertEqual(previsoes.nivel(0.11, taxa_base=0.20), "medio")
        self.assertEqual(previsoes.nivel(0.09, taxa_base=0.20), "baixo")


@override_settings(RISCO_MODELOS_DIR=MODELOS_DIR)
class PrevisoesComModeloTests(BaseTestCase):
    @classmethod
    def setUpTestData(cls):
        sintetico.persistir(sintetico.simular(hoje=HOJE, agora=AGORA, dias=365, seed=3))
        cls.empresa = sintetico.empresa_sintetica()
        with override_settings(RISCO_MODELOS_DIR=MODELOS_DIR):
            treino.treinar(cls.empresa, hoje=HOJE)
        cls.admin = Usuario.objects.get(email="admin@sintetico.example")
        cls.setor = Setor.objects.filter(id_empresa=cls.empresa).order_by("nome").first()
        cls.operador = criar_usuario(cls.empresa)
        vincular(cls.operador, cls.setor)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MODELOS_DIR, ignore_errors=True)

    def test_exige_autenticacao(self):
        self.assertEqual(self.cliente().get(URL).status_code, 401)

    def test_admin_recebe_ranking_e_cartao_do_modelo(self):
        resposta = self.cliente(self.admin).get(URL)
        self.assertEqual(resposta.status_code, 200)
        dados = resposta.json()
        self.assertEqual(dados["estado"], "ativo")
        self.assertEqual(dados["horizonte_dias"], 30)

        modelo = dados["modelo"]
        self.assertIn(modelo["algoritmo"], treino.NOMES_MODELOS)
        self.assertTrue(modelo["dados_sinteticos"])
        self.assertIn("roc_auc", modelo["metricas"])
        self.assertIn("roc_auc", modelo["referencia"])

        lista = dados["previsoes"]
        ativos = Equipamento.objects.filter(id_setor__id_empresa=self.empresa).exclude(
            status=Equipamento.Status.INATIVO
        )
        self.assertEqual(len(lista), ativos.count())
        probabilidades = [p["probabilidade"] for p in lista]
        self.assertEqual(probabilidades, sorted(probabilidades, reverse=True))
        self.assertTrue({p["nivel"] for p in lista} <= {"baixo", "medio", "alto"})
        primeiro = lista[0]
        for campo in ("tag", "nome", "id_setor", "setor_nome", "tipo_nome"):
            self.assertIn(campo, primeiro)

    def test_fator_principal_aponta_um_grupo_com_detalhe(self):
        lista = self.cliente(self.admin).get(URL).json()["previsoes"]
        fatores = [p["fator_principal"] for p in lista if p["fator_principal"]]
        self.assertTrue(fatores)
        for fator in fatores:
            self.assertIn(fator["grupo"], treino.GRUPOS)
            self.assertTrue(fator["detalhe"])

    def test_usuario_ve_so_os_equipamentos_dos_seus_setores(self):
        lista = self.cliente(self.operador).get(URL).json()["previsoes"]
        self.assertTrue(lista)
        self.assertEqual({p["id_setor"] for p in lista}, {self.setor.pk})

    def test_outra_empresa_nao_ve_o_modelo_nem_os_equipamentos(self):
        outra = criar_empresa()
        criar_setor(outra)
        admin_outra = criar_usuario(outra, perfil=Usuario.Perfil.ADMIN)
        dados = self.cliente(admin_outra).get(URL).json()
        self.assertEqual(dados["estado"], "coleta")
        self.assertNotIn("previsoes", dados)


@override_settings(RISCO_MODELOS_DIR=MODELOS_DIR)
class ModoColetaApiTests(BaseTestCase):
    def test_sem_modelo_mostra_o_progresso_da_coleta(self):
        empresa = criar_empresa()
        criar_setor(empresa)
        admin = criar_usuario(empresa, perfil=Usuario.Perfil.ADMIN)
        dados = self.cliente(admin).get(URL).json()
        self.assertEqual(dados["estado"], "coleta")
        coleta = dados["coleta"]
        self.assertEqual(coleta["falhas"], 0)
        self.assertEqual(coleta["min_falhas"], treino.MIN_FALHAS)
        self.assertEqual(coleta["min_dias"], treino.MIN_DIAS)
        self.assertFalse(coleta["suficiente"])

    def test_usuario_sem_empresa_recebe_404(self):
        usuario = Usuario.objects.create_user(email="semempresa@teste.com", nome="Sem", password="x")
        self.assertEqual(self.cliente(usuario).get(URL).status_code, 404)

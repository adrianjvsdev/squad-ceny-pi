from collections import defaultdict
from datetime import date, datetime, timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone

from config.testutils import BaseTestCase, criar_empresa
from empresas.models import Empresa, Setor
from equipamentos.models import Equipamento
from manutencao.models import AnomaliaIoT, ExecucaoPlano, PlanoManutencao
from notificacoes.models import LogAuditoria, Notificacao
from ordens_servico.models import OrdemServico, TriagemIA
from usuarios.models import Usuario

from . import sintetico

HOJE = date(2026, 11, 28)
AGORA = timezone.make_aware(datetime(2026, 11, 28, 15, 0))


def _simular(seed=42, dias=365):
    return sintetico.simular(hoje=HOJE, agora=AGORA, dias=dias, seed=seed)


def _falhas_reais(mundo, idx):
    return sum(
        1
        for o in mundo.ordens
        if o.equip == idx
        and o.tipo == OrdemServico.TipoManutencao.CORRETIVA
        and o.status != OrdemServico.Status.CANCELADA
    )


class RiscoDiarioTests(BaseTestCase):
    """As regras do sinal plantado, isoladas da aleatoriedade."""

    perfil = sintetico.TIPOS[2]  # Bomba: muito sensível à preventiva

    def test_preventiva_atrasada_aumenta_o_risco(self):
        em_dia = sintetico.risco_diario(self.perfil, 10, None, 5)
        atrasada = sintetico.risco_diario(self.perfil, self.perfil.periodicidade_dias * 2, None, 5)
        self.assertGreater(atrasada, em_dia * 3)

    def test_falha_recente_aumenta_o_risco(self):
        sem = sintetico.risco_diario(self.perfil, 10, None, 5)
        recente = sintetico.risco_diario(self.perfil, 10, 5, 5)
        self.assertGreater(recente, sem)

    def test_tipo_mais_sensivel_sofre_mais_com_atraso(self):
        motor = sintetico.TIPOS[4]
        def aumento(perfil):
            em_dia = sintetico.risco_diario(perfil, 0, None, 0)
            atrasada = sintetico.risco_diario(perfil, perfil.periodicidade_dias * 2, None, 0)
            return atrasada / em_dia
        self.assertGreater(aumento(self.perfil), aumento(motor))


class SimulacaoTests(BaseTestCase):
    """Simulação pura, sem banco."""

    def test_mesma_seed_gera_o_mesmo_mundo(self):
        def assinatura(mundo):
            return [(o.equip, o.tipo, o.status, o.abertura, o.fim) for o in mundo.ordens]
        self.assertEqual(assinatura(_simular()), assinatura(_simular()))
        self.assertNotEqual(assinatura(_simular()), assinatura(_simular(seed=7)))

    def test_nenhum_evento_no_futuro_e_datas_em_ordem(self):
        mundo = _simular()
        for o in mundo.ordens:
            self.assertLessEqual(o.abertura, AGORA)
            if o.inicio is not None:
                self.assertLessEqual(o.abertura, o.inicio)
            if o.fim is not None:
                self.assertLessEqual(o.inicio, o.fim)
                self.assertLessEqual(o.fim, AGORA)
            if o.status == OrdemServico.Status.CONCLUIDA:
                self.assertIsNotNone(o.fim)
        for a in mundo.anomalias:
            self.assertLessEqual(a.momento, AGORA)

    def test_calendario_dos_planos_aponta_para_o_futuro(self):
        for eq in _simular().equipamentos:
            self.assertGreater(eq.proxima_execucao, HOJE)

    def test_disciplina_ruim_falha_mais_que_a_boa(self):
        # Agrega várias seeds para o teste não depender da sorte de uma só.
        falhas = defaultdict(list)
        for seed in range(1, 6):
            mundo = _simular(seed=seed)
            for idx, eq in enumerate(mundo.equipamentos):
                falhas[eq.disciplina].append(_falhas_reais(mundo, idx))
        media = {nome: sum(v) / len(v) for nome, v in falhas.items()}
        self.assertGreater(media["ruim"], media["boa"] * 1.5)

    def test_volume_suficiente_para_treinar(self):
        resumo = sintetico.resumir(_simular())
        self.assertEqual(resumo["equipamentos"], 30)
        self.assertGreaterEqual(resumo["falhas"], 60)


class PersistenciaTests(BaseTestCase):
    def setUp(self):
        self.resumo = sintetico.persistir(_simular())
        self.empresa = self.resumo["empresa"]

    def test_cria_a_estrutura_da_empresa(self):
        self.assertEqual(self.empresa.nome, sintetico.EMPRESA_NOME)
        self.assertEqual(Setor.objects.filter(id_empresa=self.empresa).count(), 4)
        self.assertEqual(Usuario.objects.filter(id_empresa=self.empresa).count(), 5)
        equipamentos = Equipamento.objects.filter(id_setor__id_empresa=self.empresa)
        self.assertEqual(equipamentos.count(), 30)
        self.assertTrue(all(e.tag.startswith("SINT-") for e in equipamentos))
        self.assertEqual(PlanoManutencao.objects.filter(id_equipamento__in=equipamentos).count(), 30)

    def test_grava_todas_as_os_com_a_data_simulada(self):
        ordens = OrdemServico.objects.filter(id_equipamento__id_setor__id_empresa=self.empresa)
        self.assertEqual(ordens.count(), self.resumo["ordens"])
        # O auto_now_add não pode ter sobrescrito a data de abertura.
        mais_antiga = ordens.order_by("data_abertura").first().data_abertura
        self.assertLess(mais_antiga, AGORA - timedelta(days=300))
        self.assertFalse(ordens.filter(data_abertura__gt=AGORA).exists())

    def test_preventivas_ligadas_ao_plano_e_a_execucao(self):
        preventivas = OrdemServico.objects.filter(
            id_equipamento__id_setor__id_empresa=self.empresa,
            tipo_manutencao=OrdemServico.TipoManutencao.PREVENTIVA,
        )
        self.assertFalse(preventivas.filter(plano_origem__isnull=True).exists())
        self.assertEqual(
            ExecucaoPlano.objects.filter(id_os__in=preventivas).count(), preventivas.count()
        )

    def test_tecnico_atribuido_e_do_setor_do_equipamento(self):
        com_tecnico = OrdemServico.objects.filter(
            id_equipamento__id_setor__id_empresa=self.empresa, tecnico__isnull=False
        ).select_related("tecnico", "id_equipamento")
        self.assertTrue(com_tecnico.exists())
        for ordem in com_tecnico:
            self.assertEqual(ordem.tecnico.id_setor_id, ordem.id_equipamento.id_setor_id)
            self.assertEqual(ordem.tecnico.perfil_no_setor, "tecnico")

    def test_anomalias_e_triagens_marcadas(self):
        self.assertEqual(
            AnomaliaIoT.objects.filter(equipamento__id_setor__id_empresa=self.empresa).count(),
            self.resumo["anomalias"],
        )
        triagens = TriagemIA.objects.filter(id_os__id_equipamento__id_setor__id_empresa=self.empresa)
        self.assertTrue(triagens.exists())
        self.assertFalse(triagens.exclude(modelo_usado=sintetico.MODELO_TRIAGEM).exists())

    def test_nao_gera_log_de_auditoria_nem_notificacao(self):
        self.assertFalse(LogAuditoria.objects.exists())
        self.assertFalse(Notificacao.objects.exists())


class LimparTests(BaseTestCase):
    def test_apaga_so_a_empresa_sintetica_e_sem_auditoria(self):
        outra = criar_empresa()
        setor = Setor.objects.create(nome="Outro", id_empresa=outra)
        equipamento = Equipamento.objects.create(tag="REAL-01", nome="Real", id_setor=setor)
        ordem_real = OrdemServico.objects.create(
            titulo="OS real", tipo_manutencao="corretiva", id_equipamento=equipamento
        )
        logs_antes = LogAuditoria.objects.count()  # a OS real gerou o seu log

        sintetico.persistir(_simular())
        self.assertTrue(sintetico.limpar())

        self.assertIsNone(sintetico.empresa_sintetica())
        self.assertFalse(Equipamento.objects.filter(tag__startswith="SINT-").exists())
        self.assertFalse(Usuario.objects.filter(email__endswith=sintetico.DOMINIO).exists())
        self.assertEqual(OrdemServico.objects.count(), 1)
        self.assertTrue(OrdemServico.objects.filter(pk=ordem_real.pk).exists())
        self.assertTrue(Empresa.objects.filter(pk=outra.pk).exists())
        self.assertEqual(LogAuditoria.objects.count(), logs_antes)

    def test_auditoria_volta_a_funcionar_depois_de_limpar(self):
        sintetico.persistir(_simular(dias=60))
        sintetico.limpar()
        setor = Setor.objects.create(nome="S", id_empresa=criar_empresa())
        equipamento = Equipamento.objects.create(tag="REAL-02", nome="Real", id_setor=setor)
        OrdemServico.objects.create(titulo="OS", tipo_manutencao="corretiva", id_equipamento=equipamento)
        self.assertEqual(LogAuditoria.objects.count(), 1)

    def test_limpar_sem_empresa_devolve_false(self):
        self.assertFalse(sintetico.limpar())


class ComandoTests(BaseTestCase):
    def _rodar(self, *args):
        saida = StringIO()
        call_command("gerar_historico_sintetico", *args, stdout=saida)
        return saida.getvalue()

    def test_recusa_com_debug_false(self):
        with self.assertRaisesMessage(CommandError, "DEBUG=False"):
            self._rodar("--dias", "60")
        self.assertIsNone(sintetico.empresa_sintetica())

    @override_settings(DEBUG=True)
    def test_gera_recusa_duplicar_e_limpa(self):
        saida = self._rodar("--dias", "60")
        self.assertIn("Histórico sintético de 60 dias criado", saida)
        self.assertIn(f"admin@{sintetico.DOMINIO}", saida)
        self.assertIsNotNone(sintetico.empresa_sintetica())

        with self.assertRaisesMessage(CommandError, "já existe"):
            self._rodar("--dias", "60")

        self.assertIn("removida", self._rodar("--limpar"))
        self.assertIsNone(sintetico.empresa_sintetica())

    @override_settings(DEBUG=True)
    def test_recusa_historico_curto(self):
        with self.assertRaisesMessage(CommandError, "30 dias"):
            self._rodar("--dias", "10")

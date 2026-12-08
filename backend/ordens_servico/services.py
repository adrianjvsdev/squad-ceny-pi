"""Facade (GoF) das ordens de servico: uma interface simples (aprovar,
rejeitar, reabrir, iniciar, concluir...) sobre o subsistema que cada acao
envolve (OS, equipamento, plano preventivo, diagnostico e notificacoes).
Cada acao roda numa transacao (tudo ou nada). As views so traduzem HTTP
para estas chamadas."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from equipamentos.models import Equipamento
from manutencao.models import PlanoManutencao
from notificacoes.services import NotificacaoService
from usuarios import escopo
from usuarios.models import Usuario

from .diagnostico_ia import registrar_causa_confirmada, validar_causa_confirmada
from .models import OrdemServico
from .resolvers import resolver_tecnico


class OrdemServicoService:
    """Centraliza as regras de negocio de ordens de servico."""

    @staticmethod
    def usuario_gere_os(usuario):
        """Admin ou gestor: quem aprova, rejeita, reabre e desativa OS. O
        escopo (empresa do admin, setores do gestor) vem do get_queryset."""
        return escopo.pode_gerir(usuario)

    @staticmethod
    def tecnico_atribuido(usuario, ordem):
        """Informa se o usuario e o tecnico atribuido a ordem."""
        return (
            usuario.is_authenticated
            and usuario.perfil == Usuario.Perfil.TECNICO
            and ordem.tecnico_id is not None
            and ordem.tecnico.id_usuario_id == usuario.pk
        )

    @staticmethod
    @transaction.atomic
    def aprovar(ordem, admin_user, tecnico_id=None):
        """Aprova uma OS aberta por operador e notifica os envolvidos."""
        OrdemServicoService._validar_pendente_de_aprovacao(ordem, "aprovadas")

        tecnico_vinculo = resolver_tecnico(tecnico_id, admin_user)
        ordem.status = OrdemServico.Status.EM_ANDAMENTO
        if tecnico_vinculo is not None:
            ordem.tecnico = tecnico_vinculo
            ordem.save(update_fields=["status", "tecnico"])
        else:
            ordem.save(update_fields=["status"])

        OrdemServicoService._marcar_equipamento_em_manutencao(ordem)
        NotificacaoService.notificar_aprovacao(ordem, tecnico_vinculo)
        return ordem

    @staticmethod
    def iniciar(ordem):
        """Registra o inicio real do atendimento pelo tecnico atribuido."""
        if ordem.status != OrdemServico.Status.EM_ANDAMENTO:
            raise ValueError("Apenas OS em andamento podem ser iniciadas.")

        if ordem.data_inicio is None:
            ordem.data_inicio = timezone.now()
            ordem.save(update_fields=["data_inicio"])

        return ordem

    @staticmethod
    @transaction.atomic
    def rejeitar(ordem):
        """Rejeita uma OS aberta por operador e notifica o solicitante."""
        OrdemServicoService._validar_pendente_de_aprovacao(ordem, "rejeitadas")

        ordem.status = OrdemServico.Status.CANCELADA
        ordem.save(update_fields=["status"])
        NotificacaoService.notificar_rejeicao(ordem)
        return ordem

    @staticmethod
    @transaction.atomic
    def reabrir(ordem):
        """Reabre uma OS cancelada ou concluida e notifica o solicitante."""
        if ordem.status not in (
            OrdemServico.Status.CANCELADA,
            OrdemServico.Status.CONCLUIDA,
        ):
            raise ValueError("Apenas OS canceladas ou concluidas podem ser reabertas.")

        ordem.status = OrdemServico.Status.ABERTA
        ordem.data_inicio = None
        ordem.data_fim = None
        ordem.proxima_manutencao = None
        ordem.timestamp_retorno_operacao = None
        ordem.save(
            update_fields=[
                "status",
                "data_inicio",
                "data_fim",
                "proxima_manutencao",
                "timestamp_retorno_operacao",
            ]
        )
        NotificacaoService.notificar_reabertura(ordem)
        return ordem

    @staticmethod
    def proxima_pelo_plano(ordem):
        """Retorna a proxima execucao do plano que originou a OS, se ativo."""
        if ordem.plano_origem_id is None or not ordem.plano_origem.ativo:
            return None
        return ordem.plano_origem.proxima_execucao

    @staticmethod
    def proxima_ativa_do_equipamento(ordem):
        """Retorna a execucao mais cedo entre os planos ativos do equipamento."""
        if ordem.id_equipamento_id is None:
            return None
        return (
            PlanoManutencao.objects.filter(
                id_equipamento_id=ordem.id_equipamento_id,
                ativo=True,
            )
            .order_by("proxima_execucao")
            .values_list("proxima_execucao", flat=True)
            .first()
        )

    @staticmethod
    @transaction.atomic
    def concluir(
        ordem, relatorio=None, proxima_manutencao=None, causa_confirmada=None, causa_real=None
    ):
        """Conclui uma OS em andamento e registra o relatorio opcional.

        A proxima manutencao vem do plano ativo mais proximo do equipamento,
        quando houver. Sem plano ativo, a OS pode ser concluida sem agendar
        outra manutencao.
        Com pre-diagnostico, o tecnico pode informar qual hipotese se
        confirmou (opcional); e conferido antes de concluir."""
        if ordem.status != OrdemServico.Status.EM_ANDAMENTO:
            raise ValueError("Apenas OS em andamento podem ser concluidas.")
        confirmacao = validar_causa_confirmada(ordem, causa_confirmada, causa_real)

        proxima_do_plano = OrdemServicoService.proxima_ativa_do_equipamento(ordem)
        if proxima_do_plano is not None:
            proxima_manutencao = proxima_do_plano
        elif proxima_manutencao is not None:
            proxima_manutencao = OrdemServicoService._normalizar_proxima_manutencao(
                proxima_manutencao
            )
        agora = timezone.now()
        ordem.status = OrdemServico.Status.CONCLUIDA
        if ordem.data_inicio is None:
            ordem.data_inicio = agora
        ordem.data_fim = agora
        ordem.proxima_manutencao = proxima_manutencao
        ordem.timestamp_retorno_operacao = agora
        campos_atualizados = [
            "status",
            "data_inicio",
            "data_fim",
            "proxima_manutencao",
            "timestamp_retorno_operacao",
        ]

        if relatorio is not None:
            ordem.relatorio_intervencao = str(relatorio).strip()
            campos_atualizados.append("relatorio_intervencao")

        ordem.save(update_fields=campos_atualizados)
        if confirmacao is not None:
            registrar_causa_confirmada(ordem, confirmacao)
        OrdemServicoService._atualizar_manutencao_equipamento(
            ordem, agora, proxima_manutencao
        )
        OrdemServicoService._atualizar_plano_origem(ordem, agora)
        OrdemServicoService._liberar_equipamento_se_sem_outra_os_ativa(ordem)
        NotificacaoService.notificar_conclusao(ordem)
        return ordem

    @staticmethod
    @transaction.atomic
    def desativar_abertas(queryset):
        """Cancela ordens abertas, preservando ordens preditivas de IoT.

        Salva uma a uma (e nao com QuerySet.update) para que cada
        cancelamento dispare o post_save e chegue ao log de auditoria."""
        abertas = queryset.filter(status=OrdemServico.Status.ABERTA)
        cancelaveis = abertas.exclude(
            Q(solicitante__isnull=True)
            & Q(id_equipamento__tem_iot=True)
            & Q(tipo_manutencao=OrdemServico.TipoManutencao.PREDITIVA)
        )
        total = 0
        for ordem in cancelaveis:
            ordem.status = OrdemServico.Status.CANCELADA
            ordem.save(update_fields=["status"])
            total += 1
        return total

    @staticmethod
    def _validar_pendente_de_aprovacao(ordem, acao):
        """Garante que a OS esta aberta — a unica situacao em que pode ser
        aprovada ou rejeitada (acao: "aprovadas"/"rejeitadas"), seja ela
        aberta por operador, tecnico, admin ou pelo sistema."""
        if ordem.status == OrdemServico.Status.CANCELADA:
            raise ValueError("Esta OS ja foi rejeitada/cancelada.")
        if ordem.status != OrdemServico.Status.ABERTA:
            raise ValueError(f"Apenas OS com status aberta podem ser {acao}.")

    @staticmethod
    def _normalizar_proxima_manutencao(valor):
        if not valor:
            raise ValueError("Informe a data da proxima manutencao.")

        if isinstance(valor, str):
            valor = parse_date(valor)

        if valor is None:
            raise ValueError("Data da proxima manutencao invalida.")

        if valor < timezone.localdate():
            raise ValueError("A proxima manutencao nao pode ser anterior a hoje.")

        return valor

    @staticmethod
    def _atualizar_manutencao_equipamento(ordem, data_fim, proxima_manutencao):
        if ordem.id_equipamento_id is None:
            return

        equipamento = ordem.id_equipamento
        equipamento.ultima_manutencao = data_fim
        equipamento.proxima_manutencao = proxima_manutencao
        equipamento.save(update_fields=["ultima_manutencao", "proxima_manutencao"])

    @staticmethod
    def _atualizar_plano_origem(ordem, data_fim):
        """Registra a conclusao no plano preventivo que gerou esta OS, se houver."""
        if ordem.plano_origem_id is None:
            return

        plano = ordem.plano_origem
        plano.ultima_manutencao = data_fim
        plano.save(update_fields=["ultima_manutencao"])

    @staticmethod
    def _marcar_equipamento_em_manutencao(ordem):
        """Equipamento entra em manutencao quando a OS e aprovada (em_andamento).
        Nunca sobrescreve um equipamento marcado manualmente como inativo."""
        if ordem.id_equipamento_id is None:
            return

        equipamento = ordem.id_equipamento
        if equipamento.status == Equipamento.Status.INATIVO:
            return
        if equipamento.status != Equipamento.Status.EM_MANUTENCAO:
            equipamento.status = Equipamento.Status.EM_MANUTENCAO
            equipamento.save(update_fields=["status"])

    @staticmethod
    def _liberar_equipamento_se_sem_outra_os_ativa(ordem):
        """Ao concluir, devolve o equipamento a 'ativo' se nenhuma outra OS
        (aberta ou em andamento) ainda estiver em curso nele. Nao sobrescreve
        um equipamento marcado manualmente como inativo."""
        if ordem.id_equipamento_id is None:
            return

        equipamento = ordem.id_equipamento
        if equipamento.status != Equipamento.Status.EM_MANUTENCAO:
            return

        outra_os_ativa = (
            OrdemServico.objects.em_aberto()
            .filter(id_equipamento=equipamento)
            .exclude(pk=ordem.pk)
            .exists()
        )
        if not outra_os_ativa:
            equipamento.status = Equipamento.Status.ATIVO
            equipamento.save(update_fields=["status"])

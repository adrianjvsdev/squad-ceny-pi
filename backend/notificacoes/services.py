from django.db.models import Q

from ordens_servico.models import OrdemServico
from usuarios.models import Usuario, UsuarioSetor

from .models import Notificacao


class NotificacaoService:
    """Facade (GoF) das notificacoes: quem avisa chama um metodo
    (notificar_aprovacao...) sem conhecer destinatarios, canal nem o model
    Notificacao. Centraliza os avisos de ordens de servico e planos."""

    @staticmethod
    def _nova(
        usuario: Usuario,
        ordem: OrdemServico | None,
        tipo: str,
        titulo: str,
        mensagem: str,
    ) -> Notificacao:
        """Monta (sem salvar) uma notificacao push, ligada a uma OS quando houver."""
        return Notificacao(
            id_usuario=usuario,
            id_os=ordem,
            tipo=tipo,
            canal=Notificacao.Canal.PUSH,
            titulo=titulo,
            mensagem=mensagem,
        )

    @staticmethod
    def _criar(
        usuario: Usuario,
        ordem: OrdemServico,
        tipo: str,
        titulo: str,
        mensagem: str,
    ) -> Notificacao:
        notificacao = NotificacaoService._nova(usuario, ordem, tipo, titulo, mensagem)
        notificacao.save()
        return notificacao

    @staticmethod
    def notificar_abertura(ordem: OrdemServico) -> None:
        """Avisa os admins da empresa e os gestores do setor do equipamento
        (menos quem abriu) que uma OS esta aguardando decisao.

        So e chamado ao criar uma OS pela API (sempre com solicitante: o
        usuario autenticado); OS geradas pelo sistema usam notificar_os_sistema.
        """
        if not ordem.requer_aprovacao_admin:
            return

        solicitante = ordem.solicitante
        admins = NotificacaoService._gestao_ativa(
            solicitante.id_empresa_id,
            ordem.id_equipamento.id_setor_id if ordem.id_equipamento_id else None,
        ).exclude(pk=solicitante.pk)

        Notificacao.objects.bulk_create(
            NotificacaoService._nova(
                admin,
                ordem,
                Notificacao.Tipo.OS_ABERTA,
                f"OS #{ordem.numero_os or ordem.id_os} aguardando aprovação",
                f"{solicitante.nome} abriu uma OS: {ordem.titulo}",
            )
            for admin in admins
        )

    @staticmethod
    def notificar_os_sistema(ordem: OrdemServico) -> None:
        """Avisa os admins da empresa do equipamento e os gestores do setor
        que o sistema gerou uma OS (ex.: preventiva agendada) que aguarda
        decisao. Sem isso a OS fica parada na fila, porque nao ha solicitante
        para disparar o aviso."""
        if not ordem.requer_aprovacao_admin or ordem.id_equipamento is None:
            return

        Notificacao.objects.bulk_create(
            NotificacaoService._nova(
                admin,
                ordem,
                Notificacao.Tipo.OS_ABERTA,
                f"OS #{ordem.numero_os or ordem.id_os} aguardando aprovação",
                f"Gerada automaticamente pelo sistema: {ordem.titulo}",
            )
            for admin in NotificacaoService._gestao_ativa(
                ordem.id_equipamento.empresa_id, ordem.id_equipamento.id_setor_id
            )
        )

    @staticmethod
    def notificar_plano_vencendo(plano, hoje) -> None:
        """Avisa os admins da empresa, os gestores do setor e o tecnico
        sugerido de que a proxima ocorrencia de um plano preventivo esta chegando."""
        equipamento = plano.id_equipamento
        destinatarios = list(
            NotificacaoService._gestao_ativa(equipamento.empresa_id, equipamento.id_setor_id)
        )
        if plano.tecnico_sugerido_id is not None:
            tecnico = plano.tecnico_sugerido.id_usuario
            if tecnico.is_active and tecnico not in destinatarios:
                destinatarios.append(tecnico)

        dias = (plano.proxima_execucao - hoje).days
        quando = {0: "hoje", 1: "amanhã"}.get(dias, f"em {dias} dias")
        Notificacao.objects.bulk_create(
            NotificacaoService._nova(
                usuario,
                None,
                Notificacao.Tipo.PLANO_VENCENDO,
                f"Preventiva vence {quando}",
                f"{equipamento.tag} - {plano.descricao} "
                f"(prevista para {plano.proxima_execucao:%d/%m/%Y}).",
            )
            for usuario in destinatarios
        )

    @staticmethod
    def _gestao_ativa(empresa_id, setor_id=None):
        """Quem decide sobre as OS de um setor: os admins ativos da empresa e
        os gestores ativos vinculados ao setor."""
        if empresa_id is None:
            return Usuario.objects.none()
        quem_gere = Q(perfil=Usuario.Perfil.ADMIN)
        if setor_id is not None:
            quem_gere |= Q(
                perfil=Usuario.Perfil.GESTOR, usuariosetor_set__id_setor_id=setor_id
            )
        return Usuario.objects.filter(
            quem_gere, id_empresa_id=empresa_id, is_active=True
        ).distinct()

    @staticmethod
    def notificar_aprovacao(
        ordem: OrdemServico, tecnico_vinculo: UsuarioSetor | None = None
    ) -> None:
        """Notifica solicitante e tecnico quando uma OS e aprovada.

        OS geradas pelo sistema (preventiva/IoT) nao tem solicitante.
        """
        if ordem.solicitante is not None:
            mensagem = "Sua ordem de servico foi aprovada."
            if tecnico_vinculo is not None:
                mensagem = (
                    "Sua ordem de servico foi aprovada e atribuida ao tecnico "
                    f"{tecnico_vinculo.id_usuario.nome}."
                )

            NotificacaoService._criar(
                ordem.solicitante,
                ordem,
                Notificacao.Tipo.OS_ATUALIZADA,
                f"OS #{ordem.numero_os or ordem.id_os} aprovada",
                mensagem,
            )

        if tecnico_vinculo is not None:
            NotificacaoService._criar(
                tecnico_vinculo.id_usuario,
                ordem,
                Notificacao.Tipo.OS_ATUALIZADA,
                f"Nova OS #{ordem.numero_os or ordem.id_os} atribuida",
                f"Prioridade {ordem.prioridade}. {ordem.titulo}",
            )

    @staticmethod
    def notificar_rejeicao(ordem: OrdemServico) -> None:
        """Notifica o solicitante quando uma OS e rejeitada."""
        if ordem.solicitante is not None:
            NotificacaoService._criar(
                ordem.solicitante,
                ordem,
                Notificacao.Tipo.OS_ATUALIZADA,
                f"OS #{ordem.numero_os or ordem.id_os} rejeitada",
                "Sua ordem de servico foi rejeitada.",
            )

    @staticmethod
    def notificar_reabertura(ordem: OrdemServico) -> None:
        """Notifica o solicitante quando uma OS e reaberta."""
        if ordem.solicitante is not None:
            NotificacaoService._criar(
                ordem.solicitante,
                ordem,
                Notificacao.Tipo.OS_ATUALIZADA,
                f"OS #{ordem.numero_os or ordem.id_os} reaberta",
                "Sua ordem de servico foi reaberta.",
            )

    @staticmethod
    def notificar_conclusao(ordem: OrdemServico) -> None:
        """Notifica o solicitante quando uma OS e concluida."""
        if ordem.solicitante is not None:
            NotificacaoService._criar(
                ordem.solicitante,
                ordem,
                Notificacao.Tipo.OS_CONCLUIDA,
                f"OS #{ordem.numero_os or ordem.id_os} concluida",
                "Sua ordem de servico foi concluida pelo tecnico.",
            )

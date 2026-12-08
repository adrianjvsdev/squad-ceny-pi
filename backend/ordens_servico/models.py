from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import transaction
from django.db.models import Q
from equipamentos.models import Equipamento
from empresas.models import Empresa
from usuarios.models import Usuario


class SequenciaOS(models.Model):
    id_empresa = models.OneToOneField(
        Empresa,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="sequencia_os",
        db_column="id_empresa",
    )
    ultimo_numero = models.PositiveIntegerField(default=0)


class OrdemServicoQuerySet(models.QuerySet):
    def visiveis_para(self, usuario):
        """Admin ve a empresa toda; tecnico ve os seus setores e as OS atribuidas
        a ele; operador ve so os seus setores."""
        queryset = self.select_related(
            "solicitante",
            "tecnico",
            "tecnico__id_usuario",
            "id_equipamento",
            "plano_origem",
        )
        if usuario.perfil == Usuario.Perfil.ADMIN:
            return queryset.filter(id_equipamento__id_setor__id_empresa=usuario.id_empresa)

        setores_ids = usuario.usuariosetor_set.values_list("id_setor_id", flat=True)
        if usuario.perfil == Usuario.Perfil.TECNICO:
            return queryset.filter(
                Q(id_equipamento__id_setor__in=setores_ids)
                | Q(tecnico__id_usuario=usuario)
            ).distinct()

        return queryset.filter(id_equipamento__id_setor__in=setores_ids)

    def em_aberto(self):
        """OS ainda em curso: aberta (aguardando aprovacao) ou em andamento."""
        return self.filter(
            status__in=[OrdemServico.Status.ABERTA, OrdemServico.Status.EM_ANDAMENTO]
        )


class OrdemServico(models.Model):
    class Prioridade(models.TextChoices):
        BAIXA = "baixa", "Baixa"
        MEDIA = "media", "Média"
        ALTA = "alta", "Alta"
        CRITICA = "critica", "Crítica"

    class Status(models.TextChoices):
        ABERTA = "aberta", "Aberta"
        EM_ANDAMENTO = "em_andamento", "Em Andamento"
        CONCLUIDA = "concluida", "Concluída"
        CANCELADA = "cancelada", "Cancelada"

    class TipoManutencao(models.TextChoices):
        PREDITIVA = "preditiva", "Preditiva"
        PREVENTIVA = "preventiva", "Preventiva"
        CORRETIVA = "corretiva", "Corretiva"

    id_os = models.AutoField(primary_key=True)
    numero_os = models.PositiveIntegerField(null=True, blank=True, editable=False)
    titulo = models.CharField(max_length=300)
    descricao = models.TextField(blank=True, null=True)
    prioridade = models.CharField(
        max_length=10,
        choices=Prioridade.choices,
        default=Prioridade.MEDIA,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ABERTA,
    )
    tipo_manutencao = models.CharField(
        max_length=20,
        choices=TipoManutencao.choices,
    )
    data_abertura = models.DateTimeField(auto_now_add=True)
    data_inicio = models.DateTimeField(blank=True, null=True)
    data_fim = models.DateTimeField(blank=True, null=True)
    proxima_manutencao = models.DateField(blank=True, null=True)
    relatorio_intervencao = models.TextField(blank=True, null=True)
    timestamp_retorno_operacao = models.DateTimeField(blank=True, null=True)

    solicitante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="ordens_solicitadas",
        db_column="id_solicitante",
    )
    id_empresa = models.ForeignKey(
        Empresa,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ordens_servico",
        db_column="id_empresa",
    )
    tecnico = models.ForeignKey(
        'usuarios.UsuarioSetor',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ordens_atribuidas",
        limit_choices_to={'perfil_no_setor': 'tecnico'}, #esse cara garante somente tecnico pelo que eu vi
        db_column="id_usuario_setor",
    )
    id_equipamento = models.ForeignKey(
        Equipamento,
        on_delete=models.SET_NULL,
        null=True,
        related_name="ordens_servico",
        db_column="id_equipamento",
    )
    plano_origem = models.ForeignKey(
        "manutencao.PlanoManutencao",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ordens_geradas",
        db_column="id_plano_origem",
    )

    objects = OrdemServicoQuerySet.as_manager()

    class Meta:
        db_table = "ordens_servico"
        ordering = ["-data_abertura"]
        constraints = [
            models.UniqueConstraint(
                fields=["id_empresa", "numero_os"],
                name="os_numero_unico_por_empresa",
            ),
        ]

    def __str__(self):
        return f"OS#{self.numero_os or self.id_os} - {self.titulo}"

    def _empresa_id_para_numero(self):
        if self.id_empresa_id is not None:
            return self.id_empresa_id

        if self.id_equipamento_id is not None:
            empresa_id = self.id_equipamento.empresa_id
            if empresa_id is not None:
                return empresa_id

        if self.solicitante_id is not None:
            empresa_id = self.solicitante.id_empresa_id
            if empresa_id is not None:
                return empresa_id

        if self.plano_origem_id is not None:
            empresa_id = self.plano_origem.id_equipamento.empresa_id
            if empresa_id is not None:
                return empresa_id

        if self.tecnico_id is not None:
            return self.tecnico.id_setor.id_empresa_id

        return None

    def save(self, *args, **kwargs):
        if not self._state.adding:
            return super().save(*args, **kwargs)

        empresa_id = self._empresa_id_para_numero()
        if empresa_id is None:
            return super().save(*args, **kwargs)

        with transaction.atomic():
            sequencia, _ = SequenciaOS.objects.get_or_create(id_empresa_id=empresa_id)
            sequencia = SequenciaOS.objects.select_for_update().get(
                id_empresa_id=empresa_id
            )
            if self.numero_os is None:
                sequencia.ultimo_numero += 1
                self.numero_os = sequencia.ultimo_numero
            else:
                sequencia.ultimo_numero = max(
                    sequencia.ultimo_numero, self.numero_os
                )
            sequencia.save(update_fields=["ultimo_numero"])
            self.id_empresa_id = empresa_id
            return super().save(*args, **kwargs)

    @property
    def requer_aprovacao_admin(self) -> bool:
        """Toda OS aberta aguarda uma decisao do admin (aprovar/rejeitar),
        independente de quem ou o que a abriu — operador, tecnico, admin ou
        o sistema (preventiva/IoT). E o que diz ao frontend se deve mostrar
        as acoes de aprovar/rejeitar."""
        return self.status == self.Status.ABERTA

    @property
    def origem(self) -> str:
        """Perfil do solicitante, ou "iot"/"sistema" quando nao ha solicitante."""
        if self.solicitante is not None:
            return self.solicitante.perfil

        # IoT = OS sem usuario, em equipamento IoT e de manutencao preditiva.
        if (
            self.id_equipamento is not None
            and self.id_equipamento.tem_iot
            and self.tipo_manutencao == self.TipoManutencao.PREDITIVA
        ):
            return "iot"

        return "sistema"

    def clean(self):
        if self.tecnico and self.tecnico.perfil_no_setor != 'tecnico':
            raise ValidationError("O técnico atribuído deve ter perfil 'Técnico' no setor")
        super().clean()


class TriagemIA(models.Model):
    """Auditoria da triagem por IA que originou uma OS aberta por linguagem
    natural. So e gravada junto com a criacao efetiva da OS (o preview da
    triagem nao persiste nada). Para saber se o usuario mudou a prioridade,
    compare prioridade_sugerida com id_os.prioridade."""

    class TipoProblema(models.TextChoices):
        MECANICO = "mecanico", "Mecânico"
        ELETRICO = "eletrico", "Elétrico"
        HIDRAULICO = "hidraulico", "Hidráulico"
        SOFTWARE = "software", "Software"
        OUTRO = "outro", "Outro"

    id_triagem = models.AutoField(primary_key=True)
    id_os = models.OneToOneField(
        OrdemServico,
        on_delete=models.CASCADE,
        related_name="triagem_ia",
        db_column="id_os",
    )
    texto_original = models.TextField()
    tipo_problema = models.CharField(max_length=20, choices=TipoProblema.choices)
    justificativa_prioridade = models.TextField()
    confianca = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(1)]
    )
    modelo_usado = models.CharField(max_length=100)
    prioridade_sugerida = models.CharField(
        max_length=10,
        choices=OrdemServico.Prioridade.choices,
    )

    class Meta:
        db_table = "triagens_ia"

    def __str__(self):
        return f"Triagem IA da OS#{self.id_os_id} ({self.prioridade_sugerida})"


class DiagnosticoCausa(models.Model):
    """Pre-diagnostico de causa gerado por IA para uma OS (1:1).

    E uma sugestao anexada a OS, nunca uma etapa do fluxo: nao muda o status
    nem a descricao. O admin pode descarta-lo (com motivo) e o tecnico, ao
    concluir, informa qual hipotese se confirmou, o que mede o acerto da IA.
    causa_provavel/descricao/recomendacao/confianca resumem a hipotese
    principal no formato que a tela de detalhe da OS consome."""

    class Status(models.TextChoices):
        ATIVO = "ativo", "Ativo"
        DESCARTADO = "descartado", "Descartado"

    class CausaConfirmada(models.TextChoices):
        HIPOTESE_1 = "hipotese_1", "Hipótese 1"
        HIPOTESE_2 = "hipotese_2", "Hipótese 2"
        HIPOTESE_3 = "hipotese_3", "Hipótese 3"
        OUTRA = "outra", "Outra causa"

    id_diagnostico = models.AutoField(primary_key=True)
    id_os = models.OneToOneField(
        OrdemServico,
        on_delete=models.CASCADE,
        related_name="diagnostico_causa",
        db_column="id_os",
    )
    causa_provavel = models.CharField(max_length=200)
    descricao = models.TextField()
    recomendacao = models.TextField(blank=True, default="")
    confianca = models.FloatField(
        validators=[MinValueValidator(0), MaxValueValidator(1)]
    )
    tipo_problema = models.CharField(max_length=20, choices=TriagemIA.TipoProblema.choices)
    # [{"causa", "evidencia", "confianca"}], da mais para a menos provavel.
    hipoteses = models.JSONField(default=list)
    verificacoes = models.JSONField(default=list)
    pecas_provaveis = models.JSONField(default=list)
    cuidados_seguranca = models.JSONField(default=list)
    # O que foi enviado a IA (contagens), para a tela dizer em que se baseou.
    contexto_usado = models.JSONField(default=dict)
    modelo_usado = models.CharField(max_length=100)
    gerado_em = models.DateTimeField(auto_now_add=True)
    gerado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="diagnosticos_gerados",
        db_column="id_gerado_por",
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ATIVO)
    motivo_descarte = models.TextField(blank=True, default="")
    descartado_em = models.DateTimeField(blank=True, null=True)
    descartado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="diagnosticos_descartados",
        db_column="id_descartado_por",
    )
    causa_confirmada = models.CharField(
        max_length=12, choices=CausaConfirmada.choices, blank=True, default=""
    )
    causa_real = models.TextField(blank=True, default="")
    confirmado_em = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = "diagnosticos_causa"

    def __str__(self):
        return f"Diagnóstico da OS#{self.id_os_id}: {self.causa_provavel}"


class DiagnosticoSetor(models.Model):
    """Diagnostico geral de um setor gerado por IA a partir das OS vigentes e
    do historico recente (ver ordens_servico/diagnostico_setor_ia.py).

    E uma leitura de apoio para quem gere o setor: nao altera nenhuma OS.
    Cada geracao vira um registro novo; a tela mostra o mais recente."""

    class NivelAtencao(models.TextChoices):
        BAIXO = "baixo", "Baixo"
        MEDIO = "medio", "Médio"
        ALTO = "alto", "Alto"

    id_diagnostico_setor = models.AutoField(primary_key=True)
    setor = models.ForeignKey(
        "empresas.Setor",
        on_delete=models.CASCADE,
        related_name="diagnosticos_ia",
        db_column="id_setor",
    )
    nivel_atencao = models.CharField(max_length=10, choices=NivelAtencao.choices)
    resumo = models.TextField()
    # [{"titulo", "descricao", "gravidade", "equipamentos": [tag], "ordens": [id_os]}]
    problemas = models.JSONField(default=list)
    recomendacoes = models.JSONField(default=list)
    limitacoes = models.TextField(blank=True, default="")
    # O que foi enviado a IA (contagens), para a tela dizer em que se baseou.
    contexto_usado = models.JSONField(default=dict)
    modelo_usado = models.CharField(max_length=100)
    gerado_em = models.DateTimeField(auto_now_add=True)
    gerado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="diagnosticos_setor_gerados",
        db_column="id_gerado_por",
    )

    class Meta:
        db_table = "diagnosticos_setor"
        ordering = ["-gerado_em", "-id_diagnostico_setor"]

    def __str__(self):
        return f"Diagnóstico do setor {self.setor_id} ({self.gerado_em:%d/%m/%Y})"

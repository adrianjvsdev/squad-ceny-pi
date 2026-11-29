from django.db import transaction
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from equipamentos.models import Equipamento
from ordens_servico import diagnostico_setor_ia
from ordens_servico.serializers import DiagnosticoSetorSerializer
from ordens_servico.triagem_ia import TriagemIAErro
from ordens_servico.views import resposta_de_falha_da_ia
from usuarios import escopo
from usuarios.permissions import IsAdmin
from .models import Empresa, Setor
from .serializers import EmpresaSerializer, SetorSerializer

MSG_LER_DIAGNOSTICO = "Você não tem acesso a este setor."
MSG_GERAR_DIAGNOSTICO = (
    "Apenas o administrador ou o gestor do setor podem gerar o diagnóstico."
)


class EmpresaViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Empresas não têm criação nem exclusão via API: a empresa nasce junto
    com o admin no registro (/api/registro/) e não há caso de uso para
    apagá-la por aqui. POST e DELETE respondem 405.
    """

    serializer_class = EmpresaSerializer

    def get_permissions(self):
        # Qualquer usuário lê a própria empresa; só o admin altera.
        if self.action in ("list", "retrieve"):
            return [permissions.IsAuthenticated()]
        return [IsAdmin()]

    def get_queryset(self):
        return Empresa.objects.filter(pk=self.request.user.id_empresa_id)


class SetorViewSet(viewsets.ModelViewSet):
    serializer_class = SetorSerializer
    # Só a geração do diagnóstico por IA tem limite (ver get_throttles).
    throttle_scope = None

    def get_permissions(self):
        # Qualquer usuário lê os setores que enxerga (get_queryset); só o
        # admin cria, edita (inclusive desativa) ou exclui. O diagnóstico por
        # IA confere o acesso ao setor na própria ação.
        if self.action in ("list", "retrieve", "diagnostico_ia", "gerar_diagnostico_ia"):
            return [permissions.IsAuthenticated()]
        return [IsAdmin()]

    def get_throttles(self):
        if self.action == "gerar_diagnostico_ia":
            self.throttle_scope = "diagnostico_setor_ia"
            return [ScopedRateThrottle()]
        return super().get_throttles()

    def get_queryset(self):
        """Admin vê os setores da empresa toda; os demais (gestor, técnico e
        operador), só os setores em que têm vínculo, a mesma regra de
        equipamentos e OS (visiveis_para). Sem isso, o Mapa de Risco mostrava
        como risco "Baixo" setores cujos dados o usuário não enxerga."""
        usuario = self.request.user
        setores = Setor.objects.filter(id_empresa=usuario.id_empresa)
        if escopo.e_admin(usuario):
            return setores
        return setores.filter(usuariosetor_set__id_usuario=usuario).distinct()

    def perform_create(self, serializer):
        serializer.save(id_empresa=self.request.user.id_empresa)

    @transaction.atomic
    def perform_update(self, serializer):
        setor = serializer.save()
        # Setor inativo não mantém equipamentos operando (eles gerariam OS
        # preventivas e alertas IoT). Reativar o setor não reativa os equipamentos.
        if not setor.ativo:
            setor.equipamentos.exclude(status=Equipamento.Status.INATIVO).update(
                status=Equipamento.Status.INATIVO
            )

    # ─── Diagnóstico do setor por IA ──────────────────────────────────────

    def _resposta_diagnostico(self, setor, diagnostico, codigo_http=status.HTTP_200_OK):
        return Response(
            {
                "diagnostico": (
                    DiagnosticoSetorSerializer(diagnostico).data if diagnostico else None
                ),
                "pode_gerar": diagnostico_setor_ia.pode_gerar(self.request.user, setor),
            },
            status=codigo_http,
        )

    @action(detail=True, methods=["get"], url_path="diagnostico-ia")
    def diagnostico_ia(self, request, pk=None):
        """Último diagnóstico do setor (ou null) e se o usuário pode gerar outro."""
        setor = self.get_object()
        if not diagnostico_setor_ia.pode_ler(request.user, setor):
            return Response({"detail": MSG_LER_DIAGNOSTICO}, status=status.HTTP_403_FORBIDDEN)
        return self._resposta_diagnostico(setor, diagnostico_setor_ia.ultimo_diagnostico(setor))

    @diagnostico_ia.mapping.post
    def gerar_diagnostico_ia(self, request, pk=None):
        """Gera um novo diagnóstico do setor (admin ou gestor do setor)."""
        setor = self.get_object()
        if not diagnostico_setor_ia.pode_gerar(request.user, setor):
            return Response({"detail": MSG_GERAR_DIAGNOSTICO}, status=status.HTTP_403_FORBIDDEN)
        try:
            diagnostico = diagnostico_setor_ia.gerar_diagnostico(setor, request.user)
        except ValueError as erro:
            return Response({"detail": str(erro)}, status=status.HTTP_400_BAD_REQUEST)
        except TriagemIAErro as erro:
            return resposta_de_falha_da_ia(erro)
        return self._resposta_diagnostico(setor, diagnostico, status.HTTP_201_CREATED)

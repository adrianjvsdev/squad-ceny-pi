from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from usuarios.permissions import IsAdminOuGestor
from usuarios.services import LoteInvalido
from .models import Equipamento, TipoEquipamento
from .serializers import (
    EquipamentoSerializer,
    StatusEmLoteEquipamentosSerializer,
    TipoEquipamentoSerializer,
)
from .services import alterar_status_em_lote


class TipoEquipamentoViewSet(viewsets.ModelViewSet):
    serializer_class = TipoEquipamentoSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        usuario = self.request.user
        # Todos os usuários veem apenas tipos de sua empresa
        return TipoEquipamento.objects.filter(id_empresa=usuario.id_empresa)

    def perform_create(self, serializer):
        serializer.save(id_empresa=self.request.user.id_empresa)


class EquipamentoViewSet(viewsets.ModelViewSet):
    serializer_class = EquipamentoSerializer

    def get_permissions(self):
        # Qualquer usuário lê os equipamentos que enxerga; o admin e o gestor
        # (só nos setores dele: get_queryset + validate_id_setor) criam,
        # editam (inclusive desativam) ou excluem.
        if self.action in ("list", "retrieve"):
            return [permissions.IsAuthenticated()]
        return [IsAdminOuGestor()]

    def get_queryset(self):
        return Equipamento.objects.visiveis_para(self.request.user)

    @action(detail=False, methods=["post"], url_path="status-em-lote")
    def status_em_lote(self, request):
        """Ativa ou desativa varios equipamentos de uma vez (tudo ou nada)."""
        entrada = StatusEmLoteEquipamentosSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            atualizados = alterar_status_em_lote(
                request, entrada.validated_data["ids"], entrada.validated_data["status"]
            )
        except LoteInvalido as erro:
            return Response(
                {"detail": str(erro), "erros": erro.erros},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"atualizados": atualizados})
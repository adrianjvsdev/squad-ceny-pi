from django.contrib.auth.models import update_last_login
from rest_framework import viewsets, permissions
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.decorators import action

from . import escopo, services
from .permissions import IsAdminOuGestor
from .serializers import (
    RegistroSerializer,
    StatusEmLoteUsuariosSerializer,
    UsuarioAutoEdicaoSerializer,
    UsuarioSerializer,
    UsuarioSetorSerializer,
)
from .token import CenyTokenObtainPairSerializer


class RegistroView(APIView):
    # Rota pública: não valida o header Authorization. Sem isso, um token
    # velho salvo no navegador faz o DRF devolver 401 antes do AllowAny.
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegistroSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        usuario = serializer.save()
        update_last_login(None, usuario)

        # Mesmas claims do login; o access herda as claims do refresh.
        refresh = CenyTokenObtainPairSerializer.get_token(usuario)

        return Response(
            {"access": str(refresh.access_token), "refresh": str(refresh)},
            status=status.HTTP_201_CREATED,
        )


MSG_USUARIO_SO_LEITURA = (
    "Usuário compartilhado com outro setor: só o administrador pode alterá-lo."
)
MSG_EXCLUIR_PROPRIA_CONTA = "Você não pode excluir a sua própria conta."


def exigir_usuario_gerido(quem, usuario):
    """403 se `quem` (admin ou gestor) nao pode alterar `usuario`."""
    if not escopo.usuarios_geridos(quem).filter(pk=usuario.pk).exists():
        raise PermissionDenied(MSG_USUARIO_SO_LEITURA)


class UsuarioViewSet(viewsets.ModelViewSet):
    """Admin: a empresa toda. Gestor: lista quem tem vinculo nos setores dele
    e altera so os tecnicos e operadores exclusivos desses setores."""

    serializer_class   = UsuarioSerializer
    permission_classes = [IsAdminOuGestor]

    def get_queryset(self):
        return escopo.usuarios_visiveis(self.request.user)

    def get_serializer_class(self):
        if self.action == "update_profile":
            return UsuarioAutoEdicaoSerializer
        return super().get_serializer_class()

    def perform_create(self, serializer):
        serializer.save(id_empresa=self.request.user.id_empresa)

    def perform_update(self, serializer):
        exigir_usuario_gerido(self.request.user, serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            raise ValidationError({"detail": MSG_EXCLUIR_PROPRIA_CONTA})
        exigir_usuario_gerido(self.request.user, instance)
        instance.delete()

    @action(detail=False, methods=["post"], url_path="status-em-lote")
    def status_em_lote(self, request):
        """Ativa ou desativa varios usuarios de uma vez (tudo ou nada)."""
        entrada = StatusEmLoteUsuariosSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            atualizados = services.alterar_status_em_lote(
                request.user,
                entrada.validated_data["ids"],
                entrada.validated_data["is_active"],
            )
        except services.LoteInvalido as erro:
            return Response(
                {"detail": str(erro), "erros": erro.erros},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"atualizados": atualizados})

    @action(detail=False, methods=["get"], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        # setores_geridos: onde o usuário pode cadastrar e alterar (o front
        # filtra as listas de setor do gestor com isso).
        dados = self.get_serializer(request.user).data
        dados["setores_geridos"] = sorted(escopo.setores_geridos(request.user))
        return Response(dados)

    @action(detail=False, methods=["put", "patch"], permission_classes=[permissions.IsAuthenticated])
    def update_profile(self, request):
        """Ação para o usuário atualizar o próprio perfil (cadastro) — o
        cargo (Usuario.perfil) não pode ser alterado por aqui."""
        user = request.user
        serializer = self.get_serializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class UsuarioSetorViewSet(viewsets.ModelViewSet):
    """Vinculos usuario-setor. O gestor ve os dos setores dele e altera so os
    de usuarios que gere (as validacoes de setor e usuario ficam no serializer)."""

    serializer_class   = UsuarioSetorSerializer
    permission_classes = [IsAdminOuGestor]

    def get_queryset(self):
        return escopo.vinculos_visiveis(self.request.user)

    def perform_update(self, serializer):
        exigir_usuario_gerido(self.request.user, serializer.instance.id_usuario)
        serializer.save()

    def perform_destroy(self, instance):
        exigir_usuario_gerido(self.request.user, instance.id_usuario)
        instance.delete()

from django.db import transaction
from rest_framework import serializers
from . import escopo
from .models import Usuario, UsuarioSetor
from empresas.models import Empresa, Setor
from empresas.validators import validar_mesma_empresa


class RegistroSerializer(serializers.Serializer):
    nome_empresa = serializers.CharField(max_length=200)
    cnpj         = serializers.CharField(max_length=18)
    telefone     = serializers.CharField(max_length=20)
    nome         = serializers.CharField(max_length=200)
    email        = serializers.EmailField()
    senha        = serializers.CharField(write_only=True, min_length=6)

    def validate_cnpj(self, value):
        if Empresa.objects.filter(cnpj=value).exists():
            raise serializers.ValidationError("CNPJ já cadastrado.")
        return value

    def validate_email(self, value):
        # O e-mail vira o do usuário e o da empresa; ambos são únicos.
        if (
            Usuario.objects.filter(email=value).exists()
            or Empresa.objects.filter(email=value).exists()
        ):
            raise serializers.ValidationError("E-mail já cadastrado.")
        return value

    @transaction.atomic
    def create(self, validated_data):
        empresa = Empresa.objects.create(
            nome     = validated_data["nome_empresa"],
            cnpj     = validated_data["cnpj"],
            email    = validated_data["email"],
            telefone = validated_data["telefone"],
        )

        usuario = Usuario(
            nome       = validated_data["nome"],
            email      = validated_data["email"],
            perfil     = Usuario.Perfil.ADMIN,
            id_empresa = empresa,
            is_active  = True,
        )
        usuario.set_password(validated_data["senha"])
        usuario.save()

        return usuario


MSG_PERFIL_SO_ADMIN = "Só o administrador pode criar ou atribuir os perfis Administrador e Gestor."
MSG_SETOR_FORA_DO_ESCOPO = "Você só pode usar os setores que gerencia."
MSG_SETOR_OBRIGATORIO = "Informe o setor do usuário."
MSG_PROPRIA_CONTA_PERFIL = "Você não pode alterar a sua própria função."
MSG_PROPRIA_CONTA_STATUS = "Você não pode desativar a sua própria conta."
MSG_USUARIO_FORA_DO_ESCOPO = (
    "Usuário compartilhado com outro setor ou fora dos seus setores: só o administrador pode alterá-lo."
)


def perfil_no_setor_para(perfil):
    """Perfil do vinculo que acompanha o cargo: tecnico e gestor tem o seu;
    os demais entram como operador."""
    if perfil == Usuario.Perfil.TECNICO:
        return UsuarioSetor.PerfilSetor.TECNICO
    if perfil == Usuario.Perfil.GESTOR:
        return UsuarioSetor.PerfilSetor.GESTOR
    return UsuarioSetor.PerfilSetor.OPERADOR


class UsuarioSerializer(serializers.ModelSerializer):
    """Gerenciamento de usuarios pelo admin ou pelo gestor (so tecnicos e
    operadores dos setores dele). Para o usuario editar o proprio perfil
    (cargo nao pode ser alterado por ele mesmo), ver UsuarioAutoEdicaoSerializer.

    id_setor (so na criacao) cria o vinculo junto com o usuario: o gestor e
    obrigado a informa-lo, porque sem vinculo nao enxergaria o usuario criado."""

    password = serializers.CharField(write_only=True, required=False)
    id_setor = serializers.PrimaryKeyRelatedField(
        queryset=Setor.objects.all(), write_only=True, required=False, allow_null=True
    )
    editavel = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            "id_usuario",
            "nome",
            "email",
            "password",
            "perfil",
            "is_active",
            "notifications_enabled",
            "data_cadastro",
            "last_login",
            "id_empresa",
            "id_setor",
            "editavel",
        ]
        read_only_fields = ["id_usuario", "data_cadastro", "last_login", "id_empresa"]

    def _quem_pede(self):
        request = self.context.get("request")
        return getattr(request, "user", None)

    def get_editavel(self, obj):
        """Se quem pede pode alterar este usuario (o gestor nao altera quem
        tambem esta em outro setor). Calculado uma vez por requisicao."""
        quem = self._quem_pede()
        if quem is None or not escopo.pode_gerir(quem):
            return False
        if "_ids_geridos" not in self.context:
            self.context["_ids_geridos"] = set(
                escopo.usuarios_geridos(quem).values_list("pk", flat=True)
            )
        return obj.pk in self.context["_ids_geridos"]

    def validate_perfil(self, value):
        quem = self._quem_pede()
        if (
            quem is not None
            and escopo.e_gestor(quem)
            and value not in escopo.PERFIS_CRIADOS_PELO_GESTOR
        ):
            raise serializers.ValidationError(MSG_PERFIL_SO_ADMIN)
        return value

    def validate_id_setor(self, value):
        quem = self._quem_pede()
        if value is None or quem is None:
            return value
        validar_mesma_empresa(quem, value.id_empresa_id, "O setor deve pertencer à sua empresa.")
        if not escopo.gere_setor(quem, value.pk):
            raise serializers.ValidationError(MSG_SETOR_FORA_DO_ESCOPO)
        return value

    def validate(self, attrs):
        # A senha é opcional só na atualização.
        if self.instance is None and "password" not in attrs:
            raise serializers.ValidationError(
                {"password": self.fields["password"].error_messages["required"]}
            )

        quem = self._quem_pede()
        if self.instance is None:
            precisa_setor = attrs.get("perfil") == Usuario.Perfil.GESTOR or (
                quem is not None and escopo.e_gestor(quem)
            )
            if precisa_setor and not attrs.get("id_setor"):
                raise serializers.ValidationError({"id_setor": MSG_SETOR_OBRIGATORIO})
        else:
            attrs.pop("id_setor", None)  # o setor muda pelos vinculos, não aqui
            if quem is not None and self.instance.pk == quem.pk:
                if "perfil" in attrs and attrs["perfil"] != self.instance.perfil:
                    raise serializers.ValidationError({"perfil": MSG_PROPRIA_CONTA_PERFIL})
                if attrs.get("is_active") is False:
                    raise serializers.ValidationError({"is_active": MSG_PROPRIA_CONTA_STATUS})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")
        setor = validated_data.pop("id_setor", None)
        usuario = Usuario(**validated_data)
        usuario.set_password(password)
        usuario.save()
        if setor is not None:
            UsuarioSetor.objects.create(
                id_usuario=usuario,
                id_setor=setor,
                perfil_no_setor=perfil_no_setor_para(usuario.perfil),
            )
        return usuario

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        if password:
            instance.set_password(password)
        return super().update(instance, validated_data)


MAX_IDS_EM_LOTE = 500


class IdsEmLoteSerializer(serializers.Serializer):
    """Base das acoes em lote: lista de ids sem repeticao, de 1 a 500."""

    ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
        max_length=MAX_IDS_EM_LOTE,
    )

    def validate_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("A lista tem ids repetidos.")
        return value


class StatusEmLoteUsuariosSerializer(IdsEmLoteSerializer):
    is_active = serializers.BooleanField()


class UsuarioAutoEdicaoSerializer(UsuarioSerializer):
    """Usada em update_profile: o usuario edita a si mesmo, mas nao pode
    alterar o proprio perfil (cargo) — isso e privilegio exclusivo do admin."""

    class Meta(UsuarioSerializer.Meta):
        read_only_fields = UsuarioSerializer.Meta.read_only_fields + ["perfil"]


class UsuarioSetorSerializer(serializers.ModelSerializer):
    usuario_nome = serializers.CharField(source="id_usuario.nome", read_only=True)
    usuario_perfil = serializers.CharField(source="id_usuario.perfil", read_only=True)
    setor_nome   = serializers.CharField(source="id_setor.nome",   read_only=True)

    class Meta:
        model = UsuarioSetor
        fields = [
            "id",
            "id_usuario",
            "usuario_nome",
            "usuario_perfil",
            "id_setor",
            "setor_nome",
            "perfil_no_setor",
        ]

    def validate_id_usuario(self, value):
        quem = self.context["request"].user
        validar_mesma_empresa(
            quem,
            value.id_empresa_id,
            "O usuário deve pertencer à sua empresa.",
        )
        if escopo.e_gestor(quem) and not escopo.usuarios_geridos(quem).filter(pk=value.pk).exists():
            raise serializers.ValidationError(MSG_USUARIO_FORA_DO_ESCOPO)
        return value

    def validate_id_setor(self, value):
        quem = self.context["request"].user
        validar_mesma_empresa(
            quem,
            value.id_empresa_id,
            "O setor deve pertencer à sua empresa.",
        )
        if not escopo.gere_setor(quem, value.pk):
            raise serializers.ValidationError(MSG_SETOR_FORA_DO_ESCOPO)
        return value

    def validate_perfil_no_setor(self, value):
        # O gestor não cria outro gestor, nem pelo vínculo.
        if escopo.e_gestor(self.context["request"].user) and value == UsuarioSetor.PerfilSetor.GESTOR:
            raise serializers.ValidationError(MSG_PERFIL_SO_ADMIN)
        return value

    def validate(self, data):
        usuario = data.get("id_usuario")
        setor   = data.get("id_setor")
        if usuario and setor:
            qs = UsuarioSetor.objects.filter(id_usuario=usuario, id_setor=setor)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    "Este usuário já está associado a este setor."
                )
        return data

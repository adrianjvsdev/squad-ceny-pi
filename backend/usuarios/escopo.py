"""Quem pode gerir o que: o unico lugar com as regras de admin x gestor.

O admin gere a empresa toda. O gestor tem os mesmos poderes, mas so nos
setores em que tem vinculo (UsuarioSetor). Tecnico e operador nao gerem nada.
A leitura continua nos QuerySets visiveis_para de cada app (o gestor, como
nao e admin, ja enxerga so os setores dele); aqui ficam as regras de escrita.
"""

from django.db.models import Count, Q

from empresas.models import Setor

from .models import Usuario, UsuarioSetor

# Perfis que o gestor pode criar ou atribuir; admin e gestor so o admin cria.
PERFIS_CRIADOS_PELO_GESTOR = (Usuario.Perfil.TECNICO, Usuario.Perfil.OPERADOR)


def e_admin(usuario) -> bool:
    return usuario.is_authenticated and usuario.perfil == Usuario.Perfil.ADMIN


def e_gestor(usuario) -> bool:
    return usuario.is_authenticated and usuario.perfil == Usuario.Perfil.GESTOR


def pode_gerir(usuario) -> bool:
    """Admin ou gestor: quem tem acesso as acoes de gestao (com escopo)."""
    return e_admin(usuario) or e_gestor(usuario)


def setores_geridos(usuario) -> set[int]:
    """Ids dos setores que o usuario gere: todos os da empresa (admin), os
    dos vinculos (gestor) ou nenhum (demais)."""
    if e_admin(usuario):
        return set(
            Setor.objects.filter(id_empresa=usuario.id_empresa_id).values_list(
                "id_setor", flat=True
            )
        )
    if e_gestor(usuario):
        return set(usuario.usuariosetor_set.values_list("id_setor_id", flat=True))
    return set()


def gere_setor(usuario, setor_id) -> bool:
    if setor_id is None:
        return False
    return setor_id in setores_geridos(usuario)


def usuarios_geridos(usuario):
    """Usuarios que `usuario` pode editar, desativar ou excluir.

    Admin: todos da empresa. Gestor: tecnicos e operadores com pelo menos um
    vinculo e com TODOS os vinculos em setores dele; quem tambem esta em outro
    setor e compartilhado e so o admin altera. Demais: ninguem."""
    if e_admin(usuario):
        return Usuario.objects.filter(id_empresa=usuario.id_empresa_id)
    if not e_gestor(usuario):
        return Usuario.objects.none()

    setores = setores_geridos(usuario)
    if not setores:
        return Usuario.objects.none()
    return (
        Usuario.objects.filter(
            id_empresa=usuario.id_empresa_id,
            perfil__in=PERFIS_CRIADOS_PELO_GESTOR,
        )
        .annotate(
            vinculos=Count("usuariosetor_set", distinct=True),
            vinculos_fora=Count(
                "usuariosetor_set",
                filter=~Q(usuariosetor_set__id_setor__in=setores),
                distinct=True,
            ),
        )
        .filter(vinculos__gt=0, vinculos_fora=0)
    )


def usuarios_visiveis(usuario):
    """Usuarios que aparecem na aba Usuarios: a empresa toda (admin) ou quem
    tem vinculo nos setores do gestor, inclusive os compartilhados (so leitura)."""
    if e_admin(usuario):
        return Usuario.objects.filter(id_empresa=usuario.id_empresa_id)
    if not e_gestor(usuario):
        return Usuario.objects.none()
    return Usuario.objects.filter(
        id_empresa=usuario.id_empresa_id,
        usuariosetor_set__id_setor__in=setores_geridos(usuario),
    ).distinct()


def vinculos_visiveis(usuario):
    """Vinculos usuario-setor da aba Usuarios: os da empresa (admin) ou os dos
    setores do gestor."""
    vinculos = UsuarioSetor.objects.select_related("id_usuario", "id_setor")
    if e_admin(usuario):
        return vinculos.filter(id_usuario__id_empresa=usuario.id_empresa_id)
    if not e_gestor(usuario):
        return vinculos.none()
    return vinculos.filter(id_setor__in=setores_geridos(usuario))

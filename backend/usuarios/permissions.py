from rest_framework import permissions

from .escopo import pode_gerir


class IsAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.perfil == "admin"


class IsAdminOuGestor(permissions.BasePermission):
    """Admin ou gestor. O escopo do gestor (so os setores dele) fica no
    get_queryset e nas validacoes de cada recurso (ver usuarios/escopo.py)."""

    def has_permission(self, request, view):
        return pode_gerir(request.user)

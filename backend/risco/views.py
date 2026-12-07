from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from equipamentos.models import Equipamento

from . import previsoes


def _com_dados_do_equipamento(item, equipamento):
    return {
        **item,
        "tag": equipamento.tag,
        "nome": equipamento.nome,
        "id_setor": equipamento.id_setor_id,
        "setor_nome": equipamento.id_setor.nome if equipamento.id_setor else None,
        "tipo_nome": equipamento.id_tipo.nome if equipamento.id_tipo else None,
    }


class PrevisoesRiscoView(APIView):
    """GET /api/risco/previsoes/: risco de falha nos próximos 30 dias.

    O modelo é da empresa toda (o cartão do modelo e o modo coleta também),
    mas a lista só traz os equipamentos que o usuário enxerga."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        empresa = request.user.id_empresa
        if empresa is None:
            return Response({"detail": "Usuário sem empresa."}, status=404)

        dados = previsoes.resumo(empresa)
        if dados["estado"] == "ativo":
            visiveis = {
                e.id_equipamento: e
                for e in Equipamento.objects.visiveis_para(request.user).filter(
                    id_setor__id_empresa=empresa
                )
            }
            dados["previsoes"] = [
                _com_dados_do_equipamento(item, visiveis[item["id_equipamento"]])
                for item in dados["previsoes"]
                if item["id_equipamento"] in visiveis
            ]
        return Response(dados)

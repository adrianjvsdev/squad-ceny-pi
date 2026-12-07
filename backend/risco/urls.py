from django.urls import path

from .views import PrevisoesRiscoView

urlpatterns = [
    path("risco/previsoes/", PrevisoesRiscoView.as_view(), name="risco-previsoes"),
]

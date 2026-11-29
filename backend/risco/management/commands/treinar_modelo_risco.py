from django.core.management.base import BaseCommand, CommandError

from empresas.models import Empresa
from risco import sintetico, treino


def _pct(valor):
    return f"{valor * 100:.0f}%"


class Command(BaseCommand):
    help = (
        "Treina e avalia o modelo de risco de falha (30 dias) de uma empresa e "
        "salva o escolhido em RISCO_MODELOS_DIR. Sem --empresa, usa a empresa sintética."
    )

    def add_arguments(self, parser):
        parser.add_argument("--empresa", type=int, help="ID da empresa.")
        parser.add_argument("--seed", type=int, default=0, help="Semente dos modelos.")

    def handle(self, *args, **options):
        empresa = self._empresa(options["empresa"])
        try:
            relatorio = treino.treinar(empresa, seed=options["seed"])
        except treino.DadosInsuficientes as erro:
            self._modo_coleta(empresa, erro)
            return
        self._imprimir(empresa, relatorio)

    def _empresa(self, empresa_id):
        if empresa_id is None:
            empresa = sintetico.empresa_sintetica()
            if empresa is None:
                raise CommandError(
                    "Informe --empresa ou crie a empresa sintética com "
                    "'python manage.py gerar_historico_sintetico'."
                )
            return empresa
        try:
            return Empresa.objects.get(pk=empresa_id)
        except Empresa.DoesNotExist:
            raise CommandError(f"Empresa {empresa_id} não encontrada.")

    def _modo_coleta(self, empresa, erro):
        s = erro.situacao
        self.stdout.write(self.style.WARNING(f"{empresa.nome}: modelo não treinado — {erro}"))
        self.stdout.write(
            f"  Coletando dados: {s['falhas']} de {s['min_falhas']} falhas, "
            f"{s['dias_historico']} de {s['min_dias']} dias de histórico."
        )

    def _imprimir(self, empresa, r):
        w = self.stdout.write
        w(self.style.SUCCESS(f"Modelo de risco treinado para {empresa.nome}"))
        w(
            f"  {r['linhas']} linhas (equipamento × semana), horizonte de {r['horizonte_dias']} dias\n"
            f"  Avaliação em {r['dobras']} janelas: {r['periodo_avaliacao'][0]} a "
            f"{r['periodo_avaliacao'][1]} (taxa de falha real: {_pct(r['taxa_base_avaliacao'])})\n"
        )
        w(f"  {'Modelo':34s} {'ROC-AUC':>8s} {'PR-AUC':>7s} {'Brier':>7s} {'Top 5':>6s}")
        for nome, m in r["avaliacao"].items():
            marca = "  <- escolhido" if nome == r["escolhido"] else ""
            w(
                f"  {treino.NOMES_MODELOS[nome]:34s} {m['roc_auc']:8.3f} {m['pr_auc']:7.3f} "
                f"{m['brier']:7.4f} {_pct(m['acerto_top_k']):>6s}{marca}"
            )
        if r["supera_referencia"]:
            w(self.style.SUCCESS("\n  O modelo supera a referência simples."))
        else:
            w(self.style.WARNING("\n  O modelo NÃO supera a referência simples."))

        w("\n  Calibração (previsto x observado):")
        for faixa in r["calibracao"]:
            w(
                f"    {faixa['faixa']:>9s}: previsto {_pct(faixa['previsto']):>4s}, "
                f"observado {_pct(faixa['observado']):>4s} ({faixa['linhas']} linhas)"
            )

        w("\n  O que mais pesa (queda do ROC-AUC ao embaralhar o grupo):")
        for item in r["importancias"]:
            w(f"    {item['nome']:36s} {item['queda_roc_auc']:+.3f}")

        previsoes = treino.prever(empresa) or []
        w("\n  Maior risco de falha nos próximos 30 dias:")
        for item in previsoes[:5]:
            h = item["equipamento"]
            w(f"    {h.tag:14s} {h.nome:30s} {_pct(item['probabilidade']):>4s}")
        w(f"\n  Salvo em {treino.caminho_do_modelo(empresa)}")

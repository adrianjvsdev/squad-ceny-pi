from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from risco import sintetico


class Command(BaseCommand):
    help = (
        "Cria a empresa 'Indústria Exemplo [SINTÉTICO]' com setores, equipamentos, "
        "planos preventivos e um histórico simulado de OS para demonstrar o modelo "
        "de risco. Os dados são fictícios e não geram log de auditoria nem "
        "notificações. Use --limpar para apagar."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dias",
            type=int,
            default=730,
            help=(
                "Dias de histórico simulado (padrão: 730). Com 1 ano a avaliação do "
                "modelo varia muito de uma seed para outra."
            ),
        )
        parser.add_argument(
            "--seed", type=int, default=42, help="Semente do sorteio; mesma seed, mesmos dados."
        )
        parser.add_argument(
            "--limpar", action="store_true", help="Apaga a empresa sintética e tudo o que é dela."
        )
        parser.add_argument(
            "--force", action="store_true", help="Permite rodar com DEBUG=False."
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "DEBUG=False: este comando cria dados fictícios e não deve rodar em "
                "produção. Use --force se tiver certeza."
            )

        if options["limpar"]:
            if sintetico.limpar():
                self.stdout.write(self.style.SUCCESS("Empresa sintética removida."))
            else:
                self.stdout.write("Nenhuma empresa sintética encontrada.")
            return

        if options["dias"] < 30:
            raise CommandError("Use pelo menos 30 dias de histórico.")
        if sintetico.empresa_sintetica() is not None:
            raise CommandError(
                "A empresa sintética já existe. Rode com --limpar antes de gerar de novo."
            )

        mundo = sintetico.simular(
            hoje=timezone.localdate(),
            agora=timezone.now(),
            dias=options["dias"],
            seed=options["seed"],
        )
        resumo = sintetico.persistir(mundo)
        self._imprimir(resumo, options["dias"])

    def _imprimir(self, resumo, dias):
        por_tipo = resumo["por_tipo"]
        disciplinas = resumo["disciplinas"]
        dominio = sintetico.DOMINIO
        self.stdout.write(self.style.SUCCESS(f"Histórico sintético de {dias} dias criado."))
        self.stdout.write(
            f"  {resumo['setores']} setores, {resumo['tipos']} tipos, "
            f"{resumo['equipamentos']} equipamentos ({resumo['com_iot']} com IoT)\n"
            f"  {resumo['ordens']} OS: {por_tipo['corretiva']} corretivas "
            f"({resumo['falhas']} falhas reais), {por_tipo['preventiva']} preventivas, "
            f"{por_tipo['preditiva']} preditivas\n"
            f"  {resumo['anomalias']} anomalias IoT\n"
            f"  Disciplina de preventiva: {disciplinas['boa']} boa, "
            f"{disciplinas['media']} média, {disciplinas['ruim']} ruim\n"
            f"\nLogin: admin@{dominio} (também operador@, tecnico1@, tecnico2@, tecnico3@)"
            f" / senha {sintetico.SENHA}"
        )

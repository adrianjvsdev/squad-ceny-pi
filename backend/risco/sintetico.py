"""
Histórico sintético para demonstrar o modelo de risco de falha.

Cria uma empresa separada ("Indústria Exemplo [SINTÉTICO]") com setores,
tipos, equipamentos, planos preventivos e um ano de OS simuladas dia a dia.
As falhas seguem regras conhecidas (o "sinal plantado"), para que o modelo
de ML possa redescobri-las:

- cada tipo de equipamento tem uma taxa base de falha;
- o risco sobe quando a preventiva passa do prazo (mais em tipos sensíveis);
- quem falhou há pouco tende a falhar de novo (reincidência);
- equipamentos mais velhos falham um pouco mais;
- parte das falhas em equipamentos com IoT é precedida por anomalias.

Cada equipamento recebe uma "disciplina" de preventiva (boa, média ou ruim)
que decide atrasos e preventivas não feitas. Ela só existe na simulação:
o modelo precisa inferir o efeito dela pelos dados (atrasos, OS canceladas).

Métricas obtidas com estes dados só validam o pipeline, não a qualidade
real do modelo.

Observer: a gravação usa bulk_create, que não dispara os signals do
LogAuditoria, e o limpar() desliga a auditoria enquanto apaga. Histórico
fictício não é atividade real e não deve poluir o log nem gerar notificações.
"""

import math
import random
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.utils import timezone

from empresas.models import Empresa, Setor
from equipamentos.models import Equipamento, TipoEquipamento
from manutencao.models import AnomaliaIoT, ExecucaoPlano, PlanoManutencao
from ordens_servico.models import OrdemServico, TriagemIA
from usuarios.models import Usuario, UsuarioSetor

EMPRESA_NOME = "Indústria Exemplo [SINTÉTICO]"
EMPRESA_CNPJ = "99.999.999/0001-99"
DOMINIO = "sintetico.example"
SENHA = "123456"
MARCADOR = "[SINTÉTICO]"
MODELO_TRIAGEM = "historico-sintetico"

SETORES = ("Utilidades", "Produção", "Embalagem", "Logística")
SETORES_OPERADOR = ("Produção", "Embalagem")
# Setores atendidos por cada técnico (índice do técnico -> setores).
COBERTURA_TECNICOS = (
    ("Utilidades", "Produção"),
    ("Produção", "Embalagem"),
    ("Embalagem", "Logística", "Utilidades"),
)
ANTECEDENCIA_DIAS = 3

Status = OrdemServico.Status
Tipo = OrdemServico.TipoManutencao
Prioridade = OrdemServico.Prioridade


@dataclass(frozen=True)
class PerfilTipo:
    nome: str
    sigla: str
    descricao: str
    setores: tuple
    nomes: tuple
    fabricantes: tuple
    falhas_por_ano: float  # com a preventiva em dia
    sensibilidade_preventiva: float  # quanto o risco sobe por ciclo de atraso
    periodicidade_dias: int
    horas_reparo: tuple
    custo_reparo: tuple
    horas_preventiva: tuple
    custo_preventiva: tuple
    chance_iot: float
    instrucoes: str
    falhas: tuple  # (título, tipo de problema, relatório da intervenção)


TIPOS = (
    PerfilTipo(
        nome="Compressor",
        sigla="CMP",
        descricao="Compressores de ar e refrigeração",
        setores=("Utilidades",),
        nomes=(
            "Compressor de Ar 1",
            "Compressor de Ar 2",
            "Compressor de Ar 3",
            "Compressor de Refrigeração 1",
            "Compressor de Refrigeração 2",
        ),
        fabricantes=("Aeropress", "Ventomaq"),
        falhas_por_ano=4.0,
        sensibilidade_preventiva=1.0,
        periodicidade_dias=30,
        horas_reparo=(2, 10),
        custo_reparo=(800, 6000),
        horas_preventiva=(1, 3),
        custo_preventiva=(200, 600),
        chance_iot=0.8,
        instrucoes="Drenar condensado, trocar filtro de ar e conferir nível de óleo.",
        falhas=(
            ("Superaquecimento do compressor", "mecanico", "Limpeza do trocador de calor e troca do óleo."),
            ("Vazamento de ar na linha", "mecanico", "Substituição das conexões com vazamento."),
            ("Correia do compressor rompida", "mecanico", "Substituição da correia e ajuste da tensão."),
            ("Motor do compressor desarmando", "eletrico", "Reaperto dos bornes e troca do contator."),
        ),
    ),
    PerfilTipo(
        nome="Caldeira",
        sigla="CLD",
        descricao="Caldeiras e geradores de vapor",
        setores=("Utilidades",),
        nomes=("Caldeira 1", "Caldeira 2", "Caldeira 3", "Gerador de Vapor 1", "Gerador de Vapor 2"),
        fabricantes=("Termaq", "Vaporfort"),
        falhas_por_ano=1.0,
        sensibilidade_preventiva=1.0,
        periodicidade_dias=90,
        horas_reparo=(6, 24),
        custo_reparo=(3000, 15000),
        horas_preventiva=(3, 6),
        custo_preventiva=(800, 2000),
        chance_iot=0.8,
        instrucoes="Limpar queimador, testar válvulas de segurança e analisar a água.",
        falhas=(
            ("Falha no queimador", "mecanico", "Limpeza e regulagem do queimador."),
            ("Pressão de vapor instável", "hidraulico", "Troca da válvula reguladora de pressão."),
            ("Falha no controlador de chama", "eletrico", "Substituição do sensor de chama."),
            ("Vazamento em tubulação de vapor", "hidraulico", "Solda do trecho e teste de estanqueidade."),
        ),
    ),
    PerfilTipo(
        nome="Bomba",
        sigla="BMB",
        descricao="Bombas centrífugas",
        setores=("Utilidades", "Produção"),
        nomes=(
            "Bomba de Recalque",
            "Bomba de Circulação",
            "Bomba de Água Gelada",
            "Bomba de Condensado",
            "Bomba de Processo",
        ),
        fabricantes=("Hidrotec", "Fluxomax"),
        falhas_por_ano=2.5,
        sensibilidade_preventiva=1.5,
        periodicidade_dias=45,
        horas_reparo=(2, 8),
        custo_reparo=(500, 4000),
        horas_preventiva=(1, 2),
        custo_preventiva=(150, 400),
        chance_iot=0.4,
        instrucoes="Lubrificar rolamentos, inspecionar selo mecânico e medir vibração.",
        falhas=(
            ("Vazamento no selo mecânico", "hidraulico", "Substituição do selo mecânico."),
            ("Ruído anormal no rolamento", "mecanico", "Troca dos rolamentos e lubrificação."),
            ("Queda de pressão de recalque", "hidraulico", "Desobstrução do rotor e da sucção."),
            ("Motor da bomba desarmando", "eletrico", "Troca do relé térmico."),
        ),
    ),
    PerfilTipo(
        nome="Esteira",
        sigla="EST",
        descricao="Esteiras transportadoras",
        setores=("Produção", "Embalagem"),
        nomes=(
            "Esteira Principal",
            "Esteira de Transferência",
            "Esteira de Embalagem 1",
            "Esteira de Embalagem 2",
            "Esteira de Inspeção",
        ),
        fabricantes=("Transmec", "Rolaflex"),
        falhas_por_ano=3.0,
        sensibilidade_preventiva=0.6,
        periodicidade_dias=30,
        horas_reparo=(1, 6),
        custo_reparo=(300, 2500),
        horas_preventiva=(1, 2),
        custo_preventiva=(100, 300),
        chance_iot=0.2,
        instrucoes="Conferir alinhamento e tensão da correia, lubrificar roletes.",
        falhas=(
            ("Correia da esteira desalinhada", "mecanico", "Alinhamento e tensionamento da correia."),
            ("Rolete travado", "mecanico", "Substituição do rolete."),
            ("Sensor de presença sem leitura", "eletrico", "Troca do sensor indutivo."),
            ("Inversor de frequência em falha", "eletrico", "Reset e reparametrização do inversor."),
            ("Parada por falha no CLP", "software", "Correção e recarga do programa do CLP."),
        ),
    ),
    PerfilTipo(
        nome="Motor elétrico",
        sigla="MOT",
        descricao="Motores elétricos de acionamento",
        setores=("Produção", "Embalagem"),
        nomes=(
            "Motor do Misturador",
            "Motor do Exaustor",
            "Motor da Prensa",
            "Motor do Agitador",
            "Motor da Embaladora",
        ),
        fabricantes=("Eletrovolt", "Motorforte"),
        falhas_por_ano=1.5,
        sensibilidade_preventiva=0.3,
        periodicidade_dias=90,
        horas_reparo=(2, 8),
        custo_reparo=(400, 3500),
        horas_preventiva=(1, 2),
        custo_preventiva=(150, 400),
        chance_iot=0.3,
        instrucoes="Medir isolação e corrente, limpar ventilação e reapertar bornes.",
        falhas=(
            ("Aquecimento excessivo do motor", "eletrico", "Limpeza da ventilação e medição de corrente."),
            ("Rolamento do motor com ruído", "mecanico", "Troca dos rolamentos."),
            ("Desbalanceamento de fases", "eletrico", "Correção da ligação e troca de fusível."),
        ),
    ),
    PerfilTipo(
        nome="Empilhadeira",
        sigla="EMP",
        descricao="Empilhadeiras elétricas",
        setores=("Logística",),
        nomes=("Empilhadeira 1", "Empilhadeira 2", "Empilhadeira 3", "Empilhadeira 4", "Empilhadeira 5"),
        fabricantes=("Movicarga", "Elevamaq"),
        falhas_por_ano=4.0,
        sensibilidade_preventiva=0.6,
        periodicidade_dias=60,
        horas_reparo=(2, 12),
        custo_reparo=(500, 5000),
        horas_preventiva=(2, 4),
        custo_preventiva=(200, 700),
        chance_iot=0.0,
        instrucoes="Revisar sistema hidráulico, freios e bateria.",
        falhas=(
            ("Vazamento no sistema hidráulico", "hidraulico", "Troca das mangueiras e do retentor."),
            ("Bateria não segura carga", "eletrico", "Substituição de células da bateria."),
            ("Freio com baixa eficiência", "mecanico", "Troca das pastilhas e regulagem do freio."),
            ("Painel com código de erro", "software", "Diagnóstico e atualização do firmware do painel."),
        ),
    ),
)


@dataclass(frozen=True)
class Disciplina:
    peso: float  # chance de um equipamento receber esta disciplina
    atraso_dias: tuple  # atraso sorteado na execução da preventiva
    chance_nao_fazer: float  # preventiva gerada e cancelada (não feita)


DISCIPLINAS = {
    "boa": Disciplina(peso=0.40, atraso_dias=(0, 2), chance_nao_fazer=0.0),
    "media": Disciplina(peso=0.35, atraso_dias=(0, 10), chance_nao_fazer=0.10),
    "ruim": Disciplina(peso=0.25, atraso_dias=(5, 30), chance_nao_fazer=0.35),
}

# (tipo, limite, sentido): sentido 1 = valor acima do limite, -1 = abaixo.
SENSORES = (
    ("temperatura_alta", 80.0, 1),
    ("vibracao_alta", 7.1, 1),
    ("pressao_baixa", 110.0, -1),
)
DESVIO_POR_SEVERIDADE = {"baixa": (0.02, 0.08), "media": (0.08, 0.15), "alta": (0.15, 0.30)}


# ─── Estruturas da simulação (sem banco) ────────────────────────────────────


@dataclass
class EquipamentoSim:
    tag: str
    nome: str
    perfil: PerfilTipo
    setor: str
    disciplina: str
    instalado_em: date
    tem_iot: bool
    fabricante: str
    modelo: str
    proxima_execucao: date = None
    ultima_preventiva: datetime = None


@dataclass
class OrdemSim:
    equip: int
    tipo: str
    titulo: str
    descricao: str
    prioridade: str
    status: str
    abertura: datetime
    inicio: datetime = None
    fim: datetime = None
    custo: Decimal = None
    relatorio: str = None
    tipo_problema: str = None
    via_ia: bool = False
    data_prevista: date = None
    tecnico_n: int = 0


@dataclass
class ExecucaoSim:
    equip: int
    data_prevista: date
    ordem: int  # índice em Mundo.ordens


@dataclass
class AnomaliaSim:
    equip: int
    momento: datetime
    tipo: str
    valor: float
    limite: float
    severidade: str
    ordem: int = None  # índice da OS preditiva gerada, se houver


@dataclass
class Mundo:
    inicio: date
    hoje: date
    seed: int
    equipamentos: list
    ordens: list = field(default_factory=list)
    execucoes: list = field(default_factory=list)
    anomalias: list = field(default_factory=list)


# ─── Regras do sinal plantado ───────────────────────────────────────────────


def risco_diario(perfil, dias_desde_preventiva, dias_desde_falha, anos_operacao):
    """Probabilidade de falha num dia, pelas regras plantadas."""
    ciclos = dias_desde_preventiva / perfil.periodicidade_dias
    # Logo após a preventiva o risco é menor; passado o prazo ele dispara.
    fator_preventiva = 0.6 + 0.4 * min(ciclos, 1.0)
    fator_preventiva += 3 * perfil.sensibilidade_preventiva * max(0.0, ciclos - 1.0)
    fator_preventiva = min(fator_preventiva, 6.0)
    fator_reincidencia = 1.7 if dias_desde_falha is not None and dias_desde_falha <= 21 else 1.0
    fator_idade = 1 + 0.04 * anos_operacao
    taxa = perfil.falhas_por_ano / 365 * fator_preventiva * fator_reincidencia * fator_idade
    return 1 - math.exp(-taxa)


# ─── Simulação ──────────────────────────────────────────────────────────────


def _momento(dia, hora):
    """datetime com fuso local no dia e hora (fracionária) informados."""
    minutos = min(int(hora * 60), 24 * 60 - 1)
    return timezone.make_aware(datetime.combine(dia, time(minutos // 60, minutos % 60)))


def _situacao(inicio, fim, agora):
    """Status da OS em relação a agora: o que ainda não aconteceu fica em aberto."""
    if fim is not None and fim <= agora:
        return Status.CONCLUIDA, inicio, fim
    if inicio is not None and inicio <= agora:
        return Status.EM_ANDAMENTO, inicio, None
    return Status.ABERTA, None, None


def _custo(rng, faixa):
    return Decimal(str(round(rng.uniform(*faixa), 2)))


def _criar_equipamentos(rng, hoje):
    pesos = [d.peso for d in DISCIPLINAS.values()]
    equipamentos = []
    for perfil in TIPOS:
        for n, nome in enumerate(perfil.nomes, start=1):
            anos = rng.uniform(1, 12)
            equipamentos.append(
                EquipamentoSim(
                    tag=f"SINT-{perfil.sigla}-{n:02d}",
                    nome=nome,
                    perfil=perfil,
                    setor=perfil.setores[(n - 1) % len(perfil.setores)],
                    disciplina=rng.choices(list(DISCIPLINAS), weights=pesos)[0],
                    instalado_em=hoje - timedelta(days=int(anos * 365)),
                    tem_iot=rng.random() < perfil.chance_iot,
                    fabricante=rng.choice(perfil.fabricantes),
                    modelo=f"{perfil.sigla}-{rng.randint(100, 999)}",
                )
            )
    return equipamentos


def _registrar_anomalia(rng, mundo, idx, momento, severidade, agora):
    tipo, limite, sentido = rng.choice(SENSORES)
    desvio = rng.uniform(*DESVIO_POR_SEVERIDADE[severidade])
    anomalia = AnomaliaSim(
        equip=idx,
        momento=momento,
        tipo=tipo,
        valor=round(limite * (1 + sentido * desvio), 2),
        limite=limite,
        severidade=severidade,
    )
    # Parte das anomalias graves vira OS preditiva, como no fluxo do IoT.
    if severidade == "alta" and rng.random() < 0.5:
        equipamento = mundo.equipamentos[idx]
        abertura = momento + timedelta(minutes=2)
        inicio = abertura + timedelta(hours=rng.uniform(2, 24))
        fim = inicio + timedelta(hours=rng.uniform(1, 3))
        status, inicio, fim = _situacao(inicio, fim, agora)
        mundo.ordens.append(
            OrdemSim(
                equip=idx,
                tipo=Tipo.PREDITIVA,
                titulo=f"Manutenção Preditiva - {equipamento.nome}",
                descricao=(
                    "Anomalia detectada pelo sistema IoT\n\n"
                    f"Tipo: {anomalia.tipo}\nValor detectado: {anomalia.valor}\n"
                    f"Limite crítico: {anomalia.limite}\nSeveridade: Alta\n\n"
                    f"{MARCADOR} OS gerada pelo histórico sintético."
                ),
                prioridade=Prioridade.ALTA,
                status=status,
                abertura=abertura,
                inicio=inicio,
                fim=fim,
                custo=_custo(rng, equipamento.perfil.custo_preventiva) if fim else None,
                relatorio="Inspeção e ajuste após alerta do sensor." if fim else None,
                tecnico_n=rng.randrange(3),
            )
        )
        anomalia.ordem = len(mundo.ordens) - 1
    mundo.anomalias.append(anomalia)


def _abrir_preventiva(rng, mundo, idx, data_prevista):
    equipamento = mundo.equipamentos[idx]
    perfil = equipamento.perfil
    mundo.ordens.append(
        OrdemSim(
            equip=idx,
            tipo=Tipo.PREVENTIVA,
            titulo=f"Manutenção Preventiva - {equipamento.nome}",
            descricao=(
                "Manutenção preventiva automática\n\n"
                f"Preventiva {perfil.nome.lower()}\n\nInstruções:\n{perfil.instrucoes}"
                f"\n\nData prevista: {data_prevista:%d/%m/%Y}\n\n"
                f"{MARCADOR} OS gerada pelo histórico sintético."
            ),
            prioridade=Prioridade.MEDIA,
            status=Status.ABERTA,
            abertura=_momento(data_prevista - timedelta(days=ANTECEDENCIA_DIAS), 6),
            data_prevista=data_prevista,
            tecnico_n=rng.randrange(3),
        )
    )
    indice = len(mundo.ordens) - 1
    mundo.execucoes.append(ExecucaoSim(equip=idx, data_prevista=data_prevista, ordem=indice))
    return indice


def _registrar_falha(rng, mundo, idx, abertura, agora):
    """Cria a corretiva e devolve o fim do reparo (None se não houve reparo)."""
    equipamento = mundo.equipamentos[idx]
    perfil = equipamento.perfil
    titulo, tipo_problema, relatorio = rng.choice(perfil.falhas)
    descricao = (
        f"{titulo} em {equipamento.nome}.\n\n{MARCADOR} OS gerada pelo histórico sintético."
    )
    prioridade = rng.choices(
        [Prioridade.BAIXA, Prioridade.MEDIA, Prioridade.ALTA, Prioridade.CRITICA],
        weights=[0.15, 0.40, 0.30, 0.15],
    )[0]
    ordem = OrdemSim(
        equip=idx,
        tipo=Tipo.CORRETIVA,
        titulo=titulo,
        descricao=descricao,
        prioridade=prioridade,
        status=Status.CANCELADA,
        abertura=abertura,
        tipo_problema=tipo_problema,
        via_ia=rng.random() < 0.5,
        tecnico_n=rng.randrange(3),
    )
    mundo.ordens.append(ordem)

    # Alarme falso: a OS é rejeitada e não conta como falha.
    if rng.random() < 0.04:
        return None

    inicio = abertura + timedelta(hours=rng.uniform(0.5, 6))
    fim = inicio + timedelta(hours=rng.uniform(*perfil.horas_reparo))
    ordem.status, ordem.inicio, ordem.fim = _situacao(inicio, fim, agora)
    if ordem.fim is not None:
        ordem.custo = _custo(rng, perfil.custo_reparo)
        ordem.relatorio = relatorio

    # Anomalias que antecedem a falha (sinal aprendível do IoT).
    if equipamento.tem_iot and rng.random() < 0.6:
        janela_inicio = _momento(mundo.inicio, 0)
        for _ in range(rng.randint(1, 3)):
            momento = abertura - timedelta(hours=rng.uniform(12, 24 * 7))
            if momento >= janela_inicio:
                severidade = rng.choices(["baixa", "media", "alta"], weights=[0.1, 0.5, 0.4])[0]
                _registrar_anomalia(rng, mundo, idx, momento, severidade, agora)
    return fim


def _concluir_preventiva(rng, mundo, indice, dia, agora):
    ordem = mundo.ordens[indice]
    perfil = mundo.equipamentos[ordem.equip].perfil
    inicio = _momento(dia, rng.uniform(7, 10))
    fim = inicio + timedelta(hours=rng.uniform(*perfil.horas_preventiva))
    ordem.status, ordem.inicio, ordem.fim = _situacao(inicio, fim, agora)
    if ordem.fim is not None:
        ordem.custo = _custo(rng, perfil.custo_preventiva)
        ordem.relatorio = "Preventiva executada conforme o plano."
    return ordem.fim


def _simular_equipamento(rng, mundo, idx, agora):
    equipamento = mundo.equipamentos[idx]
    perfil = equipamento.perfil
    disciplina = DISCIPLINAS[equipamento.disciplina]
    periodo = perfil.periodicidade_dias

    # Calendário ancorado: a primeira ocorrência cai em algum ponto do 1º ciclo
    # e a anterior (antes da janela) é considerada feita em dia.
    proxima = mundo.inicio + timedelta(days=rng.randint(1, periodo))
    ultima_preventiva = proxima - timedelta(days=periodo)
    pendente = None  # (dia da execução, índice da OS)
    parado_ate = None
    ultima_falha = None

    dia = mundo.inicio
    while dia <= mundo.hoje:
        if dia == proxima:
            indice = _abrir_preventiva(rng, mundo, idx, dia)
            if rng.random() < disciplina.chance_nao_fazer:
                mundo.ordens[indice].status = Status.CANCELADA
            else:
                atraso = min(rng.randint(*disciplina.atraso_dias), periodo - 2)
                pendente = (dia + timedelta(days=atraso), indice)
            proxima = dia + timedelta(days=periodo)

        if pendente is not None and dia == pendente[0]:
            fim = _concluir_preventiva(rng, mundo, pendente[1], dia, agora)
            if fim is not None:
                ultima_preventiva = dia
                equipamento.ultima_preventiva = fim
            pendente = None

        parado = parado_ate is not None and parado_ate >= _momento(dia, 0)
        if not parado:
            p = risco_diario(
                perfil,
                dias_desde_preventiva=(dia - ultima_preventiva).days,
                dias_desde_falha=(dia - ultima_falha).days if ultima_falha else None,
                anos_operacao=(dia - equipamento.instalado_em).days / 365,
            )
            if rng.random() < p:
                abertura = _momento(dia, rng.uniform(6, 22))
                if abertura <= agora:
                    fim = _registrar_falha(rng, mundo, idx, abertura, agora)
                    if fim is not None:
                        parado_ate = fim
                        ultima_falha = dia

        # Alarmes falsos do IoT: ruído para o modelo não ter um sinal perfeito.
        if equipamento.tem_iot and rng.random() < 0.012:
            momento = _momento(dia, rng.uniform(0, 24))
            if momento <= agora:
                severidade = rng.choices(["baixa", "media", "alta"], weights=[0.5, 0.4, 0.1])[0]
                _registrar_anomalia(rng, mundo, idx, momento, severidade, agora)

        dia += timedelta(days=1)

    equipamento.proxima_execucao = proxima


def simular(hoje, agora, dias=730, seed=42):
    """Simula o histórico sem tocar no banco. Mesma seed e datas, mesmo mundo."""
    rng = random.Random(seed)
    inicio = hoje - timedelta(days=dias)
    mundo = Mundo(inicio=inicio, hoje=hoje, seed=seed, equipamentos=_criar_equipamentos(rng, hoje))
    for idx in range(len(mundo.equipamentos)):
        _simular_equipamento(rng, mundo, idx, agora)
    return mundo


# ─── Gravação no banco ──────────────────────────────────────────────────────


def empresa_sintetica():
    return Empresa.objects.filter(cnpj=EMPRESA_CNPJ).first()


@transaction.atomic
def persistir(mundo):
    """Grava o mundo simulado numa empresa nova. Devolve um resumo com contagens."""
    desde = _momento(mundo.inicio, 8)
    empresa = Empresa.objects.create(
        nome=EMPRESA_NOME,
        cnpj=EMPRESA_CNPJ,
        email=f"contato@{DOMINIO}",
        telefone="(11) 0000-0000",
    )

    def novo_usuario(login, nome, perfil):
        return Usuario.objects.create_user(
            email=f"{login}@{DOMINIO}",
            nome=nome,
            password=SENHA,
            perfil=perfil,
            id_empresa=empresa,
        )

    novo_usuario("admin", "Admin Sintético", Usuario.Perfil.ADMIN)
    operador = novo_usuario("operador", "Operador Sintético", Usuario.Perfil.OPERADOR)
    tecnicos = [
        novo_usuario(f"tecnico{n}", f"Técnico Sintético {n}", Usuario.Perfil.TECNICO)
        for n in range(1, len(COBERTURA_TECNICOS) + 1)
    ]

    setores = {nome: Setor.objects.create(nome=nome, id_empresa=empresa) for nome in SETORES}
    vinculos = {nome: [] for nome in SETORES}
    for tecnico, cobertura in zip(tecnicos, COBERTURA_TECNICOS):
        for nome in cobertura:
            vinculos[nome].append(
                UsuarioSetor.objects.create(
                    id_usuario=tecnico,
                    id_setor=setores[nome],
                    perfil_no_setor=UsuarioSetor.PerfilSetor.TECNICO,
                )
            )
    for nome in SETORES_OPERADOR:
        UsuarioSetor.objects.create(
            id_usuario=operador,
            id_setor=setores[nome],
            perfil_no_setor=UsuarioSetor.PerfilSetor.OPERADOR,
        )

    tipos = {
        perfil.nome: TipoEquipamento.objects.create(
            nome=perfil.nome, descricao=perfil.descricao, id_empresa=empresa
        )
        for perfil in TIPOS
    }

    equipamentos = Equipamento.objects.bulk_create(
        [
            Equipamento(
                tag=eq.tag,
                nome=eq.nome,
                fabricante=eq.fabricante,
                modelo=eq.modelo,
                data_instalacao=eq.instalado_em,
                data_entrada_operacao=_momento(eq.instalado_em, 8),
                id_setor=setores[eq.setor],
                id_tipo=tipos[eq.perfil.nome],
                tem_iot=eq.tem_iot,
            )
            for eq in mundo.equipamentos
        ]
    )

    planos = PlanoManutencao.objects.bulk_create(
        [
            PlanoManutencao(
                descricao=f"Preventiva {eq.perfil.nome.lower()}",
                tipo=PlanoManutencao.Tipo.PREVENTIVA,
                periodicidade_dias=eq.perfil.periodicidade_dias,
                proxima_execucao=eq.proxima_execucao,
                id_equipamento=equipamento,
                id_setor=equipamento.id_setor,
                ultima_manutencao=eq.ultima_preventiva,
                dias_antecedencia=ANTECEDENCIA_DIAS,
                prioridade=Prioridade.MEDIA,
                tecnico_sugerido=vinculos[eq.setor][0],
                duracao_estimada_horas=Decimal(str(sum(eq.perfil.horas_preventiva) / 2)),
                instrucoes=eq.perfil.instrucoes,
            )
            for eq, equipamento in zip(mundo.equipamentos, equipamentos)
        ]
    )

    def tecnico_da(ordem):
        if ordem.status not in (Status.EM_ANDAMENTO, Status.CONCLUIDA):
            return None
        opcoes = vinculos[mundo.equipamentos[ordem.equip].setor]
        return opcoes[ordem.tecnico_n % len(opcoes)]

    def solicitante_da(ordem):
        if ordem.tipo != Tipo.CORRETIVA:
            return None  # preventiva e preditiva são abertas pelo sistema
        setor = mundo.equipamentos[ordem.equip].setor
        if setor in SETORES_OPERADOR:
            return operador
        opcoes = vinculos[setor]
        return opcoes[ordem.tecnico_n % len(opcoes)].id_usuario

    def proxima_da(ordem):
        if ordem.tipo != Tipo.PREVENTIVA or ordem.status != Status.CONCLUIDA:
            return None
        periodo = mundo.equipamentos[ordem.equip].perfil.periodicidade_dias
        return ordem.data_prevista + timedelta(days=periodo)

    ordens = OrdemServico.objects.bulk_create(
        [
            OrdemServico(
                titulo=o.titulo,
                descricao=o.descricao,
                prioridade=o.prioridade,
                status=o.status,
                tipo_manutencao=o.tipo,
                custo=o.custo,
                data_inicio=o.inicio,
                data_fim=o.fim,
                proxima_manutencao=proxima_da(o),
                relatorio_intervencao=o.relatorio,
                timestamp_retorno_operacao=o.fim,
                solicitante=solicitante_da(o),
                tecnico=tecnico_da(o),
                id_equipamento=equipamentos[o.equip],
                plano_origem=planos[o.equip] if o.tipo == Tipo.PREVENTIVA else None,
            )
            for o in mundo.ordens
        ],
        batch_size=500,
    )
    # data_abertura é auto_now_add: o bulk_create grava "agora" e o
    # bulk_update (que não passa pelo auto_now_add) põe a data simulada.
    for ordem, sim in zip(ordens, mundo.ordens):
        ordem.data_abertura = sim.abertura
    OrdemServico.objects.bulk_update(ordens, ["data_abertura"], batch_size=200)

    execucoes = ExecucaoPlano.objects.bulk_create(
        [
            ExecucaoPlano(
                id_plano=planos[e.equip],
                id_equipamento=equipamentos[e.equip],
                data_prevista=e.data_prevista,
                id_os=ordens[e.ordem],
                status=ExecucaoPlano.Status.GERADA,
            )
            for e in mundo.execucoes
        ],
        batch_size=500,
    )
    for execucao, sim in zip(execucoes, mundo.execucoes):
        execucao.criado_em = mundo.ordens[sim.ordem].abertura
    ExecucaoPlano.objects.bulk_update(execucoes, ["criado_em"], batch_size=200)

    anomalias = AnomaliaIoT.objects.bulk_create(
        [
            AnomaliaIoT(
                equipamento=equipamentos[a.equip],
                tipo=a.tipo,
                valor=a.valor,
                valor_limite=a.limite,
                severidade=a.severidade,
                os_gerada=ordens[a.ordem] if a.ordem is not None else None,
            )
            for a in mundo.anomalias
        ],
        batch_size=500,
    )
    for anomalia, sim in zip(anomalias, mundo.anomalias):
        anomalia.detectada_em = sim.momento
    AnomaliaIoT.objects.bulk_update(anomalias, ["detectada_em"], batch_size=200)

    TriagemIA.objects.bulk_create(
        [
            TriagemIA(
                id_os=ordem,
                texto_original=f"{sim.titulo} no equipamento {mundo.equipamentos[sim.equip].nome}",
                tipo_problema=sim.tipo_problema,
                justificativa_prioridade=f"{MARCADOR} Triagem gerada pelo histórico sintético.",
                confianca=0.85,
                modelo_usado=MODELO_TRIAGEM,
                prioridade_sugerida=sim.prioridade,
            )
            for ordem, sim in zip(ordens, mundo.ordens)
            if sim.tipo == Tipo.CORRETIVA and sim.via_ia
        ],
        batch_size=500,
    )

    # Estado final dos equipamentos, coerente com as OS geradas.
    for idx, equipamento in enumerate(equipamentos):
        dele = [o for o in mundo.ordens if o.equip == idx]
        concluidas = [o.fim for o in dele if o.status == Status.CONCLUIDA]
        equipamento.ultima_manutencao = max(concluidas) if concluidas else None
        equipamento.proxima_manutencao = mundo.equipamentos[idx].proxima_execucao
        if any(o.status == Status.EM_ANDAMENTO for o in dele):
            equipamento.status = Equipamento.Status.EM_MANUTENCAO
    Equipamento.objects.bulk_update(
        equipamentos, ["ultima_manutencao", "proxima_manutencao", "status"], batch_size=200
    )

    Empresa.objects.filter(pk=empresa.pk).update(data_cadastro=desde)
    Usuario.objects.filter(id_empresa=empresa).update(data_cadastro=desde)

    return resumir(mundo, empresa)


def resumir(mundo, empresa=None):
    por_tipo = {t: 0 for t in (Tipo.CORRETIVA, Tipo.PREVENTIVA, Tipo.PREDITIVA)}
    for ordem in mundo.ordens:
        por_tipo[ordem.tipo] += 1
    falhas = sum(
        1 for o in mundo.ordens if o.tipo == Tipo.CORRETIVA and o.status != Status.CANCELADA
    )
    return {
        "empresa": empresa,
        "setores": len(SETORES),
        "tipos": len(TIPOS),
        "equipamentos": len(mundo.equipamentos),
        "com_iot": sum(eq.tem_iot for eq in mundo.equipamentos),
        "ordens": len(mundo.ordens),
        "por_tipo": por_tipo,
        "falhas": falhas,
        "anomalias": len(mundo.anomalias),
        "disciplinas": {
            nome: sum(eq.disciplina == nome for eq in mundo.equipamentos) for nome in DISCIPLINAS
        },
    }


# ─── Limpeza ────────────────────────────────────────────────────────────────


@contextmanager
def sem_auditoria():
    """Desliga os receivers do LogAuditoria (Observer) durante o bloco."""
    from notificacoes import signals

    receivers = (
        (post_save, signals.log_ordem_servico, OrdemServico),
        (post_delete, signals.log_ordem_servico_delete, OrdemServico),
        (post_save, signals.log_plano_manutencao, PlanoManutencao),
        (post_delete, signals.log_plano_manutencao_delete, PlanoManutencao),
    )
    for sinal, receiver, sender in receivers:
        sinal.disconnect(receiver, sender=sender)
    try:
        yield
    finally:
        for sinal, receiver, sender in receivers:
            sinal.connect(receiver, sender=sender)


@transaction.atomic
def limpar():
    """Apaga a empresa sintética e tudo dela. Devolve False se ela não existe."""
    empresa = empresa_sintetica()
    if empresa is None:
        return False
    with sem_auditoria():
        # Equipamento e Usuario usam SET_NULL para a empresa/setor, então
        # não somem em cascata e precisam ser apagados explicitamente.
        equipamentos = Equipamento.objects.filter(
            Q(id_setor__id_empresa=empresa) | Q(id_tipo__id_empresa=empresa)
        )
        OrdemServico.objects.filter(id_equipamento__in=equipamentos).delete()
        equipamentos.delete()  # planos, execuções e anomalias vão em cascata
        Usuario.objects.filter(id_empresa=empresa).delete()
        empresa.delete()  # setores e tipos vão em cascata
    return True

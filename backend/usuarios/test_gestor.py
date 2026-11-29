"""Cargo Gestor: poderes do admin, mas so nos setores em que tem vinculo.

Cenario: na mesma empresa, a Dispensa (setor A, gestor_a) e a Expedicao
(setor B, gestor_b). Um tecnico atende so a Dispensa, um operador so a
Expedicao e um tecnico atende as duas (compartilhado: so o admin altera).
"""

from datetime import timedelta

from django.utils import timezone

from config.testutils import (
    BaseTestCase,
    Cenario,
    criar_equipamento,
    criar_setor,
    criar_usuario,
    vincular,
)
from equipamentos.models import Equipamento
from manutencao.models import PlanoManutencao
from notificacoes.models import Notificacao
from ordens_servico.models import OrdemServico
from usuarios import escopo
from usuarios.models import Usuario, UsuarioSetor

P = Usuario.Perfil
PS = UsuarioSetor.PerfilSetor


class GestorBase(BaseTestCase):
    def setUp(self):
        self.c = Cenario()  # empresa, admin e o setor A (= self.c.setor)
        self.outra = Cenario()
        self.setor_a = self.c.setor
        self.setor_b = criar_setor(self.c.empresa, "Expedição")

        self.gestor_a = criar_usuario(self.c.empresa, P.GESTOR)
        vincular(self.gestor_a, self.setor_a, PS.GESTOR)
        self.gestor_b = criar_usuario(self.c.empresa, P.GESTOR)
        vincular(self.gestor_b, self.setor_b, PS.GESTOR)

        self.tecnico_a = self.c.tecnico  # só no setor A
        self.operador_a = self.c.operador  # só no setor A
        self.operador_b = criar_usuario(self.c.empresa, P.OPERADOR)
        vincular(self.operador_b, self.setor_b, PS.OPERADOR)
        self.compartilhado = criar_usuario(self.c.empresa, P.TECNICO)
        self.vinc_comp_a = vincular(self.compartilhado, self.setor_a, PS.TECNICO)
        vincular(self.compartilhado, self.setor_b, PS.TECNICO)
        self.vinc_tecnico_b = UsuarioSetor.objects.get(
            id_usuario=self.compartilhado, id_setor=self.setor_b
        )

        self.equip_a = self.c.equipamento
        self.equip_b = criar_equipamento(self.setor_b)

    def como(self, usuario):
        return self.cliente(usuario)


# ─── Escopo ─────────────────────────────────────────────────────────────────


class EscopoTests(GestorBase):
    def test_setores_geridos(self):
        self.assertEqual(escopo.setores_geridos(self.gestor_a), {self.setor_a.pk})
        self.assertEqual(
            escopo.setores_geridos(self.c.admin), {self.setor_a.pk, self.setor_b.pk}
        )
        self.assertEqual(escopo.setores_geridos(self.tecnico_a), set())

    def test_usuarios_geridos_pelo_gestor_exclui_compartilhado_admin_e_gestor(self):
        ids = set(escopo.usuarios_geridos(self.gestor_a).values_list("pk", flat=True))
        self.assertEqual(ids, {self.tecnico_a.pk, self.operador_a.pk})

    def test_gestor_sem_setor_nao_gere_ninguem(self):
        sem_setor = criar_usuario(self.c.empresa, P.GESTOR)
        self.assertFalse(escopo.usuarios_geridos(sem_setor).exists())

    def test_me_informa_os_setores_geridos(self):
        for usuario, esperado in (
            (self.gestor_a, [self.setor_a.pk]),
            (self.c.admin, sorted([self.setor_a.pk, self.setor_b.pk])),
            (self.tecnico_a, []),
        ):
            resp = self.cliente(usuario).get("/api/usuarios/me/")
            self.assertEqual(resp.data["setores_geridos"], esperado)


# ─── Usuários ───────────────────────────────────────────────────────────────


class GestorUsuariosTests(GestorBase):
    URL = "/api/usuarios/"

    def novo(self, **extra):
        return {
            "nome": "Novo",
            "email": "novo@teste.com",
            "password": "abc123",
            "perfil": "operador",
            **extra,
        }

    def test_lista_quem_tem_vinculo_nos_setores_dele_com_editavel(self):
        resp = self.como(self.gestor_a).get(self.URL)
        self.assertEqual(resp.status_code, 200)
        editavel = {u["id_usuario"]: u["editavel"] for u in resp.data}
        self.assertEqual(
            editavel,
            {
                self.gestor_a.pk: False,
                self.tecnico_a.pk: True,
                self.operador_a.pk: True,
                self.compartilhado.pk: False,
            },
        )

    def test_admin_continua_vendo_e_editando_a_empresa_toda(self):
        resp = self.como(self.c.admin).get(self.URL)
        outros = [u for u in resp.data if u["id_usuario"] != self.c.admin.pk]
        self.assertEqual(len(resp.data), 7)
        self.assertTrue(all(u["editavel"] for u in outros))

    def test_tecnico_e_operador_continuam_sem_acesso(self):
        self.assertEqual(self.como(self.tecnico_a).get(self.URL).status_code, 403)
        self.assertEqual(self.como(self.operador_a).get(self.URL).status_code, 403)

    def test_gestor_cria_tecnico_no_setor_dele_com_vinculo(self):
        resp = self.como(self.gestor_a).post(
            self.URL, self.novo(perfil="tecnico", id_setor=self.setor_a.pk), format="json"
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        novo = Usuario.objects.get(email="novo@teste.com")
        self.assertEqual(novo.id_empresa, self.c.empresa)
        vinculo = novo.usuariosetor_set.get()
        self.assertEqual((vinculo.id_setor, vinculo.perfil_no_setor), (self.setor_a, PS.TECNICO))

    def test_gestor_nao_cria_sem_setor_nem_em_outro_setor(self):
        client = self.como(self.gestor_a)
        sem_setor = client.post(self.URL, self.novo(), format="json")
        self.assertEqual(sem_setor.status_code, 400)
        self.assertIn("id_setor", sem_setor.data)
        outro = client.post(self.URL, self.novo(id_setor=self.setor_b.pk), format="json")
        self.assertEqual(outro.status_code, 400)
        self.assertIn("id_setor", outro.data)
        self.assertFalse(Usuario.objects.filter(email="novo@teste.com").exists())

    def test_gestor_nao_cria_admin_nem_gestor(self):
        for perfil in ("admin", "gestor"):
            resp = self.como(self.gestor_a).post(
                self.URL, self.novo(perfil=perfil, id_setor=self.setor_a.pk), format="json"
            )
            self.assertEqual(resp.status_code, 400)
            self.assertIn("perfil", resp.data)
        self.assertFalse(Usuario.objects.filter(email="novo@teste.com").exists())

    def test_gestor_edita_quem_e_so_do_setor_dele(self):
        resp = self.como(self.gestor_a).patch(
            f"{self.URL}{self.tecnico_a.pk}/", {"nome": "Renomeado"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.tecnico_a.refresh_from_db()
        self.assertEqual(self.tecnico_a.nome, "Renomeado")

    def test_gestor_nao_edita_nem_exclui_compartilhado(self):
        client = self.como(self.gestor_a)
        url = f"{self.URL}{self.compartilhado.pk}/"
        self.assertEqual(client.patch(url, {"nome": "X"}, format="json").status_code, 403)
        self.assertEqual(client.delete(url).status_code, 403)
        self.assertTrue(Usuario.objects.filter(pk=self.compartilhado.pk).exists())

    def test_gestor_nao_ve_usuario_de_outro_setor_nem_de_outra_empresa(self):
        client = self.como(self.gestor_a)
        self.assertEqual(client.get(f"{self.URL}{self.operador_b.pk}/").status_code, 404)
        self.assertEqual(client.patch(
            f"{self.URL}{self.operador_b.pk}/", {"nome": "X"}, format="json"
        ).status_code, 404)
        self.assertEqual(client.get(f"{self.URL}{self.outra.operador.pk}/").status_code, 404)

    def test_gestor_nao_promove_ninguem_a_admin_ou_gestor(self):
        for perfil in ("admin", "gestor"):
            resp = self.como(self.gestor_a).patch(
                f"{self.URL}{self.operador_a.pk}/", {"perfil": perfil}, format="json"
            )
            self.assertEqual(resp.status_code, 400)
        self.operador_a.refresh_from_db()
        self.assertEqual(self.operador_a.perfil, P.OPERADOR)

    def test_gestor_exclui_quem_e_so_do_setor_dele(self):
        resp = self.como(self.gestor_a).delete(f"{self.URL}{self.operador_a.pk}/")
        self.assertEqual(resp.status_code, 204)

    def test_admin_cria_gestor_com_setor_e_vinculo_de_gestor(self):
        client = self.como(self.c.admin)
        sem_setor = client.post(self.URL, self.novo(perfil="gestor"), format="json")
        self.assertEqual(sem_setor.status_code, 400)
        self.assertIn("id_setor", sem_setor.data)

        resp = client.post(
            self.URL, self.novo(perfil="gestor", id_setor=self.setor_b.pk), format="json"
        )
        self.assertEqual(resp.status_code, 201)
        vinculo = UsuarioSetor.objects.get(id_usuario__email="novo@teste.com")
        self.assertEqual(vinculo.perfil_no_setor, PS.GESTOR)

    def test_ninguem_desativa_exclui_ou_muda_a_propria_funcao(self):
        client = self.como(self.c.admin)
        url = f"{self.URL}{self.c.admin.pk}/"
        self.assertEqual(client.patch(url, {"is_active": False}, format="json").status_code, 400)
        self.assertEqual(client.patch(url, {"perfil": "tecnico"}, format="json").status_code, 400)
        self.assertEqual(client.delete(url).status_code, 400)
        self.c.admin.refresh_from_db()
        self.assertTrue(self.c.admin.is_active)
        self.assertEqual(self.c.admin.perfil, P.ADMIN)
        # Editar o próprio nome continua permitido.
        self.assertEqual(client.patch(url, {"nome": "Eu"}, format="json").status_code, 200)


class GestorVinculosTests(GestorBase):
    URL = "/api/usuario-setor/"

    def test_lista_so_vinculos_dos_setores_dele(self):
        resp = self.como(self.gestor_a).get(self.URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual({v["id_setor"] for v in resp.data}, {self.setor_a.pk})

    def test_nao_move_usuario_para_setor_que_nao_gere(self):
        resp = self.como(self.gestor_a).patch(
            f"{self.URL}{self.c.vinculo_tecnico.pk}/", {"id_setor": self.setor_b.pk}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.c.vinculo_tecnico.refresh_from_db()
        self.assertEqual(self.c.vinculo_tecnico.id_setor, self.setor_a)

    def test_nao_altera_vinculo_de_usuario_compartilhado(self):
        client = self.como(self.gestor_a)
        url = f"{self.URL}{self.vinc_comp_a.pk}/"
        self.assertEqual(
            client.patch(url, {"perfil_no_setor": "operador"}, format="json").status_code, 403
        )
        self.assertEqual(client.delete(url).status_code, 403)
        self.assertEqual(client.get(f"{self.URL}{self.vinc_tecnico_b.pk}/").status_code, 404)

    def test_nao_cria_vinculo_de_gestor(self):
        sem_vinculo = criar_usuario(self.c.empresa, P.OPERADOR)
        vincular(sem_vinculo, self.setor_a)
        resp = self.como(self.gestor_a).patch(
            f"{self.URL}{sem_vinculo.usuariosetor_set.get().pk}/",
            {"perfil_no_setor": "gestor"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)


# ─── Equipamentos, planos e OS ──────────────────────────────────────────────


class GestorEquipamentosTests(GestorBase):
    URL = "/api/equipamentos/"

    def test_cria_so_nos_setores_dele(self):
        client = self.como(self.gestor_a)
        ok = client.post(self.URL, {"nome": "Bomba", "id_setor": self.setor_a.pk}, format="json")
        self.assertEqual(ok.status_code, 201, ok.data)
        fora = client.post(self.URL, {"nome": "Bomba", "id_setor": self.setor_b.pk}, format="json")
        self.assertEqual(fora.status_code, 400)
        sem_setor = client.post(self.URL, {"nome": "Bomba"}, format="json")
        self.assertEqual(sem_setor.status_code, 400)

    def test_edita_e_desativa_os_dele_mas_nao_os_de_outro_setor(self):
        client = self.como(self.gestor_a)
        ok = client.patch(f"{self.URL}{self.equip_a.pk}/", {"status": "inativo"}, format="json")
        self.assertEqual(ok.status_code, 200)
        fora = client.patch(f"{self.URL}{self.equip_b.pk}/", {"status": "inativo"}, format="json")
        self.assertEqual(fora.status_code, 404)

    def test_nao_move_equipamento_para_setor_que_nao_gere(self):
        resp = self.como(self.gestor_a).patch(
            f"{self.URL}{self.equip_a.pk}/", {"id_setor": self.setor_b.pk}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_admin_tira_o_setor_sem_erro_500(self):
        resp = self.como(self.c.admin).patch(
            f"{self.URL}{self.equip_a.pk}/", {"id_setor": None}, format="json"
        )
        self.assertEqual(resp.status_code, 200)


class GestorPlanosTests(GestorBase):
    URL = "/api/planos-manutencao/"

    def payload(self, equipamento, setor):
        return {
            "descricao": "Trocar filtro",
            "tipo": "preventiva",
            "periodicidade_dias": 30,
            "proxima_execucao": (timezone.localdate() + timedelta(days=5)).isoformat(),
            "id_equipamento": equipamento.pk,
            "id_setor": setor.pk,
        }

    def test_agenda_so_nos_setores_dele(self):
        client = self.como(self.gestor_a)
        ok = client.post(self.URL, self.payload(self.equip_a, self.setor_a), format="json")
        self.assertEqual(ok.status_code, 201, ok.data)
        fora = client.post(self.URL, self.payload(self.equip_b, self.setor_b), format="json")
        self.assertEqual(fora.status_code, 400)
        self.assertEqual(PlanoManutencao.objects.count(), 1)

    def test_tecnico_sugerido_precisa_ser_de_setor_dele(self):
        resp = self.como(self.gestor_a).post(
            self.URL,
            {**self.payload(self.equip_a, self.setor_a), "tecnico_sugerido": self.vinc_tecnico_b.pk},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("tecnico_sugerido", resp.data)


class GestorOrdensTests(GestorBase):
    URL = "/api/ordens-servico/"

    def criar_os(self, equipamento):
        return OrdemServico.objects.create(
            titulo="Vazamento",
            tipo_manutencao=OrdemServico.TipoManutencao.CORRETIVA,
            id_equipamento=equipamento,
            solicitante=self.operador_a,
        )

    def test_aprova_os_do_setor_dele_e_nao_ve_as_de_outro(self):
        client = self.como(self.gestor_a)
        os_a, os_b = self.criar_os(self.equip_a), self.criar_os(self.equip_b)
        ok = client.patch(f"{self.URL}{os_a.pk}/aprovar/", {}, format="json")
        self.assertEqual(ok.status_code, 200)
        fora = client.patch(f"{self.URL}{os_b.pk}/aprovar/", {}, format="json")
        self.assertEqual(fora.status_code, 404)

    def test_so_atribui_tecnico_vinculado_aos_setores_dele(self):
        ordem = self.criar_os(self.equip_a)
        resp = self.como(self.gestor_a).patch(
            f"{self.URL}{ordem.pk}/aprovar/", {"tecnico_id": self.vinc_tecnico_b.pk}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        ordem.refresh_from_db()
        self.assertEqual(ordem.status, OrdemServico.Status.ABERTA)

    def test_tecnico_continua_sem_poder_aprovar(self):
        ordem = self.criar_os(self.equip_a)
        resp = self.como(self.tecnico_a).patch(f"{self.URL}{ordem.pk}/aprovar/", {}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_abertura_avisa_o_admin_e_so_o_gestor_do_setor(self):
        resp = self.como(self.operador_a).post(
            self.URL,
            {"titulo": "Vazamento", "tipo_manutencao": "corretiva", "id_equipamento": self.equip_a.pk},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        avisados = set(
            Notificacao.objects.filter(tipo=Notificacao.Tipo.OS_ABERTA).values_list(
                "id_usuario", flat=True
            )
        )
        self.assertEqual(avisados, {self.c.admin.pk, self.gestor_a.pk})

    def test_gestor_inativo_nao_e_avisado(self):
        self.gestor_a.is_active = False
        self.gestor_a.save()
        self.como(self.operador_a).post(
            self.URL,
            {"titulo": "Vazamento", "tipo_manutencao": "corretiva", "id_equipamento": self.equip_a.pk},
            format="json",
        )
        self.assertFalse(Notificacao.objects.filter(id_usuario=self.gestor_a).exists())


class GestorSemPoderDeAdminTests(GestorBase):
    def test_nao_cria_edita_nem_desativa_setor(self):
        client = self.como(self.gestor_a)
        self.assertEqual(
            client.post("/api/setores/", {"nome": "Novo"}, format="json").status_code, 403
        )
        self.assertEqual(
            client.patch(
                f"/api/setores/{self.setor_a.pk}/", {"ativo": False}, format="json"
            ).status_code,
            403,
        )

    def test_nao_edita_a_empresa(self):
        resp = self.como(self.gestor_a).patch(
            f"/api/empresas/{self.c.empresa.pk}/", {"nome": "X"}, format="json"
        )
        self.assertEqual(resp.status_code, 403)


# ─── Ações em lote ──────────────────────────────────────────────────────────


class StatusEmLoteUsuariosTests(GestorBase):
    URL = "/api/usuarios/status-em-lote/"

    def test_admin_desativa_e_reativa_varios(self):
        client = self.como(self.c.admin)
        ids = [self.tecnico_a.pk, self.operador_b.pk]
        resp = client.post(self.URL, {"ids": ids, "is_active": False}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {"atualizados": 2})
        self.assertFalse(Usuario.objects.filter(pk__in=ids, is_active=True).exists())

        client.post(self.URL, {"ids": ids, "is_active": True}, format="json")
        self.assertEqual(Usuario.objects.filter(pk__in=ids, is_active=True).count(), 2)

    def test_nao_inclui_a_propria_conta_e_nada_muda(self):
        resp = self.como(self.c.admin).post(
            self.URL, {"ids": [self.tecnico_a.pk, self.c.admin.pk], "is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["erros"][0]["id"], self.c.admin.pk)
        self.tecnico_a.refresh_from_db()
        self.assertTrue(self.tecnico_a.is_active)

    def test_gestor_com_usuario_fora_do_escopo_nada_muda(self):
        ids = [self.tecnico_a.pk, self.compartilhado.pk, self.outra.operador.pk]
        resp = self.como(self.gestor_a).post(
            self.URL, {"ids": ids, "is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(
            {e["id"] for e in resp.data["erros"]}, {self.compartilhado.pk, self.outra.operador.pk}
        )
        self.assertFalse(Usuario.objects.filter(pk__in=ids, is_active=False).exists())

    def test_gestor_desativa_os_do_setor_dele(self):
        resp = self.como(self.gestor_a).post(
            self.URL, {"ids": [self.tecnico_a.pk, self.operador_a.pk], "is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 200)

    def test_entrada_invalida_400(self):
        client = self.como(self.c.admin)
        for corpo in (
            {"ids": [], "is_active": False},
            {"ids": [self.tecnico_a.pk, self.tecnico_a.pk], "is_active": False},
            {"ids": [self.tecnico_a.pk]},
            {"ids": list(range(1, 502)), "is_active": False},
        ):
            self.assertEqual(client.post(self.URL, corpo, format="json").status_code, 400, corpo)

    def test_tecnico_403(self):
        resp = self.como(self.tecnico_a).post(
            self.URL, {"ids": [self.operador_a.pk], "is_active": False}, format="json"
        )
        self.assertEqual(resp.status_code, 403)


class StatusEmLoteEquipamentosTests(GestorBase):
    URL = "/api/equipamentos/status-em-lote/"

    def test_admin_desativa_varios(self):
        resp = self.como(self.c.admin).post(
            self.URL, {"ids": [self.equip_a.pk, self.equip_b.pk], "status": "inativo"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, {"atualizados": 2})
        self.assertEqual(Equipamento.objects.filter(status="inativo").count(), 2)

    def test_um_com_os_em_aberto_e_nenhum_e_desativado(self):
        OrdemServico.objects.create(
            titulo="Vazamento",
            tipo_manutencao=OrdemServico.TipoManutencao.CORRETIVA,
            id_equipamento=self.equip_b,
        )
        resp = self.como(self.c.admin).post(
            self.URL, {"ids": [self.equip_a.pk, self.equip_b.pk], "status": "inativo"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual([e["id"] for e in resp.data["erros"]], [self.equip_b.pk])
        self.assertIn("OS em aberto", resp.data["detail"])
        self.assertIn(self.equip_b.tag, resp.data["detail"])
        self.assertFalse(Equipamento.objects.filter(status="inativo").exists())

    def test_nao_reativa_em_setor_inativo(self):
        self.equip_b.status = Equipamento.Status.INATIVO
        self.equip_b.save()
        self.setor_b.ativo = False
        self.setor_b.save()
        resp = self.como(self.c.admin).post(
            self.URL, {"ids": [self.equip_b.pk], "status": "ativo"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_gestor_so_nos_setores_dele(self):
        client = self.como(self.gestor_a)
        fora = client.post(
            self.URL, {"ids": [self.equip_a.pk, self.equip_b.pk], "status": "inativo"}, format="json"
        )
        self.assertEqual(fora.status_code, 400)
        self.assertEqual([e["id"] for e in fora.data["erros"]], [self.equip_b.pk])
        self.assertFalse(Equipamento.objects.filter(status="inativo").exists())

        ok = client.post(self.URL, {"ids": [self.equip_a.pk], "status": "inativo"}, format="json")
        self.assertEqual(ok.status_code, 200)

    def test_operador_403(self):
        resp = self.como(self.operador_a).post(
            self.URL, {"ids": [self.equip_a.pk], "status": "inativo"}, format="json"
        )
        self.assertEqual(resp.status_code, 403)

    def test_status_invalido_400(self):
        resp = self.como(self.c.admin).post(
            self.URL, {"ids": [self.equip_a.pk], "status": "em_manutencao"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

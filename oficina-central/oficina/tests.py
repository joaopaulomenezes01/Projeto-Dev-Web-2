from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Cliente, HistoricoOrdem, Mecanico, OrdemServico, Veiculo


class FluxoOficinaTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user("atendente", password="senha-de-teste")
        self.client.force_login(self.usuario)
        self.cliente = Cliente.objects.create(nome="Maria Souza", telefone="8199999-0000")
        self.veiculo = Veiculo.objects.create(
            cliente=self.cliente, placa="ABC1D23", marca="Fiat", modelo="Uno", ano=2012
        )
        self.mecanico = Mecanico.objects.create(nome="Carlos")

    def nova_ordem(self, **extra):
        dados = dict(veiculo=self.veiculo, mecanico=self.mecanico, descricao="Troca de óleo")
        dados.update(extra)
        with mock.patch("oficina.signals.publicar_evento"):
            with self.captureOnCommitCallbacks(execute=True):
                return OrdemServico.objects.create(**dados)

    def test_paginas_de_lista_abrem(self):
        for nome in ["cliente", "veiculo", "mecanico", "ordemservico", "notificacao"]:
            resposta = self.client.get(reverse(f"{nome}_lista"))
            self.assertEqual(resposta.status_code, 200, nome)

    def test_crud_de_cliente(self):
        r = self.client.post(reverse("cliente_criar"), {"nome": "João", "telefone": "", "email": ""})
        self.assertRedirects(r, reverse("cliente_lista"))
        novo = Cliente.objects.get(nome="João")
        self.client.post(reverse("cliente_editar", args=[novo.pk]), {"nome": "João P.", "telefone": "", "email": ""})
        novo.refresh_from_db()
        self.assertEqual(novo.nome, "João P.")
        self.client.post(reverse("cliente_excluir", args=[novo.pk]))
        self.assertFalse(Cliente.objects.filter(pk=novo.pk).exists())

    def test_criar_ordem_pela_interface(self):
        with mock.patch("oficina.signals.publicar_evento"):
            r = self.client.post(
                reverse("ordemservico_criar"),
                {
                    "veiculo": self.veiculo.pk,
                    "mecanico": self.mecanico.pk,
                    "descricao": "Freios",
                    "status": "aberta",
                    "valor_estimado": "350.00",
                },
            )
        self.assertRedirects(r, reverse("ordemservico_lista"))
        self.assertEqual(OrdemServico.objects.count(), 1)

    def test_ordem_criada_publica_evento_e_gera_historico(self):
        with mock.patch("oficina.signals.publicar_evento") as publicar:
            with self.captureOnCommitCallbacks(execute=True):
                ordem = OrdemServico.objects.create(
                    veiculo=self.veiculo, mecanico=self.mecanico, descricao="Revisão"
                )
        publicar.assert_called_once_with(ordem)
        self.assertEqual(HistoricoOrdem.objects.filter(ordem=ordem).count(), 1)

    def test_mudar_status_publica_novo_evento(self):
        ordem = self.nova_ordem()
        with mock.patch("oficina.signals.publicar_evento") as publicar:
            with self.captureOnCommitCallbacks(execute=True):
                ordem.status = OrdemServico.Status.PRONTO
                ordem.save()
        publicar.assert_called_once()
        self.assertEqual(ordem.historico.count(), 2)

    def test_salvar_sem_mudar_status_nao_publica(self):
        ordem = self.nova_ordem()
        with mock.patch("oficina.signals.publicar_evento") as publicar:
            with self.captureOnCommitCallbacks(execute=True):
                ordem.descricao = "Outra descrição"
                ordem.save()
        publicar.assert_not_called()
        self.assertEqual(ordem.historico.count(), 1)

    def test_concluir_preenche_data_de_conclusao(self):
        ordem = self.nova_ordem()
        self.assertIsNone(ordem.data_conclusao)
        ordem.status = OrdemServico.Status.CONCLUIDA
        with mock.patch("oficina.signals.publicar_evento"):
            ordem.save()
        self.assertIsNotNone(ordem.data_conclusao)
    
    def test_busca_e_filtro_por_status(self):
        self.nova_ordem(descricao="Troca de óleo")
        self.nova_ordem(descricao="Alinhamento", status=OrdemServico.Status.PRONTO)
        url = reverse("ordemservico_lista")

        todos = self.client.get(url).context["object_list"]
        self.assertEqual(len(todos), 2)

        por_status = self.client.get(url, {"status": "pronto"}).context["object_list"]
        self.assertEqual([o.descricao for o in por_status], ["Alinhamento"])

        por_busca = self.client.get(url, {"q": "abc1d23"}).context["object_list"]
        self.assertEqual(len(por_busca), 2)

        por_cliente = self.client.get(url, {"q": "maria"}).context["object_list"]
        self.assertEqual(len(por_cliente), 2)

        vazio = self.client.get(url, {"q": "inexistente"}).context["object_list"]
        self.assertEqual(len(vazio), 0)

    def test_detalhe_da_ordem_mostra_historico(self):
        ordem = self.nova_ordem()
        r = self.client.get(reverse("ordemservico_detalhe", args=[ordem.pk]))
        self.assertContains(r, "Histórico")
        self.assertContains(r, "Aberta")


class AutenticacaoTests(TestCase):
    def test_visitante_e_enviado_para_o_login(self):
        r = self.client.get(reverse("cliente_lista"))
        self.assertRedirects(r, f"{reverse('login')}?next={reverse('cliente_lista')}")

    def test_visitante_nao_cria_nem_exclui(self):
        r = self.client.post(reverse("cliente_criar"), {"nome": "Intruso"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Cliente.objects.filter(nome="Intruso").exists())

    def test_login_com_senha_correta_abre_o_sistema(self):
        User.objects.create_user("atendente", password="senha-de-teste")
        r = self.client.post(
            reverse("login"),
            {"username": "atendente", "password": "senha-de-teste"},
        )
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)

    def test_login_com_senha_errada_mostra_erro(self):
        User.objects.create_user("atendente", password="senha-de-teste")
        r = self.client.post(
            reverse("login"),
            {"username": "atendente", "password": "errada"},
        )
        self.assertContains(r, "Usuário ou senha incorretos")

    def test_sair_encerra_a_sessao(self):
        usuario = User.objects.create_user("atendente", password="senha-de-teste")
        self.client.force_login(usuario)
        self.client.post(reverse("logout"))
        r = self.client.get(reverse("cliente_lista"))
        self.assertEqual(r.status_code, 302)


class AdminTests(TestCase):
    def test_admin_continua_com_login_proprio(self):
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/admin/login/", r["Location"])
        self.assertEqual(self.client.get("/admin/login/").status_code, 200)


class RegrasDeNegocioTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user("atendente", password="senha-de-teste")
        self.client.force_login(self.usuario)
        self.cliente = Cliente.objects.create(nome="Maria Souza", telefone="8199999-0000")
        self.veiculo = Veiculo.objects.create(
            cliente=self.cliente, placa="ABC1D23", marca="Fiat", modelo="Uno", ano=2012
        )
        self.mecanico = Mecanico.objects.create(nome="Carlos")

    def criar(self, veiculo=None, mecanico=None, **extra):
        dados = {
            "veiculo": veiculo or self.veiculo,
            "mecanico": mecanico or self.mecanico,
            "descricao": "Serviço de manutenção",
            "valor_estimado": 100,
        }
        dados.update(extra)
        with mock.patch("oficina.signals.publicar_evento"):
            return OrdemServico.objects.create(**dados)

    def test_ordem_concluida_nao_pode_ser_reaberta(self):
        ordem = self.criar(status=OrdemServico.Status.CONCLUIDA)
        ordem.status = OrdemServico.Status.ABERTA
        with self.assertRaises(ValidationError) as contexto:
            ordem.full_clean()
        self.assertIn("status", contexto.exception.message_dict)

    def test_pronta_ou_concluida_exige_valor(self):
        for status in (OrdemServico.Status.PRONTO, OrdemServico.Status.CONCLUIDA):
            with self.subTest(status=status):
                ordem = self.criar(status=status, valor_estimado=0)
                with self.assertRaises(ValidationError) as contexto:
                    ordem.full_clean()
                self.assertIn("valor_estimado", contexto.exception.message_dict)

    def test_veiculo_nao_pode_ter_duas_ordens_ativas(self):
        self.criar()
        segunda = self.criar()
        with self.assertRaises(ValidationError) as contexto:
            segunda.full_clean()
        self.assertIn("veiculo", contexto.exception.message_dict)

    def test_veiculo_pode_ter_nova_ordem_apos_conclusao(self):
        ordem = self.criar()
        ordem.status = OrdemServico.Status.CONCLUIDA
        ordem.save()
        nova = OrdemServico(
            veiculo=self.veiculo,
            mecanico=self.mecanico,
            descricao="Novo serviço",
            valor_estimado=100,
        )
        nova.full_clean()

    def test_mecanico_tem_limite_de_cinco_ordens_ativas(self):
        for indice in range(5):
            veiculo = Veiculo.objects.create(
                cliente=self.cliente,
                placa=f"XYZ{indice:04d}",
                marca="Fiat",
                modelo="Uno",
                ano=2012,
            )
            self.criar(veiculo=veiculo)
        sexto_veiculo = Veiculo.objects.create(
            cliente=self.cliente,
            placa="XYZ0005",
            marca="Fiat",
            modelo="Uno",
            ano=2012,
        )
        sexta = self.criar(veiculo=sexto_veiculo)
        with self.assertRaises(ValidationError) as contexto:
            sexta.full_clean()
        self.assertIn("mecanico", contexto.exception.message_dict)

    def test_editar_ordem_ativa_nao_conflita_com_ela_mesma(self):
        ordem = self.criar()
        ordem.full_clean()

    def test_tela_mostra_erro_de_veiculo_com_ordem_ativa(self):
        self.criar()
        resposta = self.client.post(
            reverse("ordemservico_criar"),
            {
                "veiculo": self.veiculo.pk,
                "mecanico": self.mecanico.pk,
                "descricao": "Outro serviço",
                "status": OrdemServico.Status.ABERTA,
                "valor_estimado": "100.00",
            },
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Este veículo já tem uma ordem ativa")
        self.assertEqual(OrdemServico.objects.count(), 1)


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "testes-cache-ordens",
        }
    }
)
class CacheOrdensTests(TestCase):
    def setUp(self):
        cache.clear()
        usuario = User.objects.create_user("atendente", password="senha-de-teste")
        self.client.force_login(usuario)

    def test_lista_cria_chave_de_cache(self):
        resposta = self.client.get(reverse("ordemservico_lista"))
        self.assertEqual(resposta.status_code, 200)
        self.assertIsNotNone(cache.get("ordens_por_status"))

    def test_mudar_status_invalida_cache_e_lista_atualiza_contagem(self):
        cliente = Cliente.objects.create(nome="Maria Souza")
        veiculo = Veiculo.objects.create(
            cliente=cliente, placa="ABC1D23", marca="Fiat", modelo="Uno", ano=2012
        )
        mecanico = Mecanico.objects.create(nome="Carlos")
        with mock.patch("oficina.signals.publicar_evento"):
            ordem = OrdemServico.objects.create(
                veiculo=veiculo,
                mecanico=mecanico,
                descricao="Troca de óleo",
                valor_estimado=100,
            )

        self.client.get(reverse("ordemservico_lista"))
        self.assertIsNotNone(cache.get("ordens_por_status"))

        ordem.status = OrdemServico.Status.PRONTO
        with mock.patch("oficina.signals.publicar_evento"):
            with self.captureOnCommitCallbacks(execute=True):
                ordem.save()

        self.assertIsNone(cache.get("ordens_por_status"))
        resposta = self.client.get(reverse("ordemservico_lista"))
        self.assertEqual(
            resposta.context["contagens_status"][OrdemServico.Status.PRONTO], 1
        )

    def test_contadores_incluem_status_sem_ordens(self):
        resposta = self.client.get(reverse("ordemservico_lista"))
        contagens = resposta.context["contagens_status"]
        self.assertEqual(
            set(contagens),
            {status for status, _ in OrdemServico.Status.choices},
        )
        self.assertTrue(all(contagem == 0 for contagem in contagens.values()))
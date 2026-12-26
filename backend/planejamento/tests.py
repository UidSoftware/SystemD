from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APITestCase

from financeiro.models import Categoria, Conta, Despesa, Receita, SubCategoria
from usuarios.models import Usuario

from .models import PlanoOrcamentario, PlanoOrcamentarioItem
from .services.realizado import realizado_por_mes

D = Decimal
ANO = 2026


def user(email, perfil):
    return Usuario.objects.create_user(email=email, nome=perfil, password='s', perfil=perfil)


class Base(APITestCase):
    def setUp(self):
        self.admin = user('admin@uid.com', 'ADMIN')
        self.fin = user('fin@uid.com', 'FINANCEIRO')
        self.cont = user('cont@uid.com', 'CONTABILIDADE')
        self.op = user('op@uid.com', 'OPERACIONAL')
        self.conta = Conta.objects.create(nome='Caixa', tipo='CAIXA', saldo_inicial=D('0'), created_by=self.admin)
        self.saas = Categoria.objects.create(nome='SaaS T', tipo='ENTRADA')
        self.infra = Categoria.objects.create(nome='Infra T', tipo='SAIDA')
        self.combustivel = Categoria.objects.create(nome='Combustivel T', tipo='SAIDA')
        self.moto = SubCategoria.objects.create(categoria=self.combustivel, nome='Moto')
        self.carro = SubCategoria.objects.create(categoria=self.combustivel, nome='Carro')
        self.client.force_authenticate(self.admin)

    # helpers ---------------------------------------------------------------
    def receita(self, valor, ref, status='RECEBIDO', categoria=None, desconto='0', **kw):
        return Receita.objects.create(
            descricao='r', tipo='MENSALIDADE', status=status, valor_bruto=D(valor), desconto=D(desconto),
            valor_liquido=D(valor), conta=self.conta, vencimento=ref, referencia_mes=ref,
            recebimento=ref if status == 'RECEBIDO' else None, categoria=categoria, created_by=self.admin, **kw,
        )

    def despesa(self, valor, ref, status='PAGO', categoria=None, pagamento=None, **kw):
        return Despesa.objects.create(
            descricao='d', tipo='FIXA', status=status, valor_bruto=D(valor), valor_liquido=D(valor),
            conta=self.conta, vencimento=ref, referencia_mes=ref,
            pagamento=(pagamento or ref) if status == 'PAGO' else None,
            categoria=categoria, created_by=self.admin, **kw,
        )

    def plano(self, ano=ANO):
        r = self.client.post(reverse('planos-orcamentarios-list'), {'ano': ano}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        return PlanoOrcamentario.objects.get(pk=r.data['id'])

    def url(self, plano, acao):
        return reverse(f'planos-orcamentarios-{acao}', args=[plano.pk])

    def grade(self, plano, itens):
        return self.client.put(self.url(plano, 'grade'), {'itens': itens}, format='json')

    def comparativo(self, plano, mes, **params):
        r = self.client.get(self.url(plano, 'comparativo'), {'mes': mes, **params})
        self.assertEqual(r.status_code, 200, getattr(r, 'data', r))
        return r.data

    @staticmethod
    def grupo(dados, lado, categoria_id):
        return next(g for g in dados[lado] if g['categoria_id'] == categoria_id)


class RealizadoCompetenciaTest(Base):
    def test_usa_referencia_mes_e_nao_data_de_pagamento(self):
        # referente a março, pago em abril: conta em março (competência)
        self.despesa('300', date(ANO, 3, 1), categoria=self.infra, pagamento=date(ANO, 4, 10))
        real = realizado_por_mes(ANO)
        self.assertEqual(real[('SAIDA', self.infra.pk, None, 3)], D('300'))
        self.assertNotIn(('SAIDA', self.infra.pk, None, 4), real)

    def test_ignora_pendente_estornado_e_inativo(self):
        ref = date(ANO, 2, 1)
        self.despesa('10', ref, categoria=self.infra)
        self.despesa('20', ref, status='PENDENTE', categoria=self.infra)
        self.despesa('40', ref, categoria=self.infra, estornado=True)
        self.despesa('80', ref, categoria=self.infra, is_active=False)
        self.receita('5', ref, status='PENDENTE', categoria=self.saas)
        real = realizado_por_mes(ANO)
        self.assertEqual(real[('SAIDA', self.infra.pk, None, 2)], D('10'))
        self.assertNotIn(('ENTRADA', self.saas.pk, None, 2), real)

    def test_receita_usa_valor_liquido(self):
        self.receita('100', date(ANO, 1, 1), categoria=self.saas, desconto='15')
        self.assertEqual(realizado_por_mes(ANO)[('ENTRADA', self.saas.pk, None, 1)], D('85'))

    def test_sem_categoria_aparece_no_comparativo(self):
        self.despesa('70', date(ANO, 5, 1), categoria=None)
        p = self.plano()
        dados = self.comparativo(p, 5)
        g = self.grupo(dados, 'despesas', None)
        self.assertEqual(g['categoria_nome'], 'Sem categoria')
        self.assertEqual(g['mes']['realizado'], D('70'))
        self.assertTrue(g['mes']['alerta'])  # saiu dinheiro sem nada planejado

    def test_subcategoria_vai_pra_linha_dela_e_resto_pra_geral(self):
        ref = date(ANO, 6, 1)
        self.despesa('50', ref, categoria=self.combustivel, subcategoria=self.moto)
        self.despesa('30', ref, categoria=self.combustivel)
        p = self.plano()
        dados = self.comparativo(p, 6)
        g = self.grupo(dados, 'despesas', self.combustivel.pk)
        self.assertEqual(g['mes']['realizado'], D('80'))
        linhas = {l['subcategoria_id']: l for l in g['linhas']}
        self.assertEqual(linhas[self.moto.pk]['mes']['realizado'], D('50'))
        self.assertEqual(linhas[None]['mes']['realizado'], D('30'))
        self.assertNotIn(self.carro.pk, linhas)  # sem plano nem realizado: escondida

    def test_subcategoria_de_outra_categoria_cai_na_geral(self):
        self.despesa('12', date(ANO, 1, 1), categoria=self.infra, subcategoria=self.moto)
        self.assertEqual(realizado_por_mes(ANO)[('SAIDA', self.infra.pk, None, 1)], D('12'))

    def test_aporte_nao_entra(self):
        from financeiro.models import Aporte
        Aporte.objects.create(tipo='SOCIO', descricao='a', valor=D('1000'), conta=self.conta,
                              data=date(ANO, 1, 5), responsavel='Luiz', created_by=self.admin)
        p = self.plano()
        self.assertEqual(self.comparativo(p, 1)['totais']['receitas']['mes']['realizado'], D('0'))

    def test_totais_batem_com_dre(self):
        for mes in (1, 2, 3):
            ref = date(ANO, mes, 1)
            self.receita(str(100 * mes), ref, categoria=self.saas, desconto='10')
            self.despesa(str(30 * mes), ref, categoria=self.infra)
            self.despesa('3', ref, categoria=None)
            self.despesa('99', ref, categoria=self.infra, estornado=True)
        p = self.plano()
        dre = self.client.get(reverse('dre'), {'ano': ANO}).data
        for mes in (1, 2, 3):
            t = self.comparativo(p, mes)['totais']
            m = dre['meses'][mes - 1]
            self.assertEqual(t['receitas']['mes']['realizado'], m['receita_liquida'])
            self.assertEqual(t['despesas']['mes']['realizado'], m['total_despesas'])
            self.assertEqual(t['resultado']['mes']['realizado'], m['resultado'])
        t = self.comparativo(p, 12)['totais']
        self.assertEqual(t['resultado']['ano']['realizado'], dre['totais_ano']['resultado'])


class DesvioTest(Base):
    def test_sinal_e_favoravel_receita_e_despesa(self):
        p = self.plano()
        self.grade(p, [
            {'categoria': self.saas.pk, 'mes': 1, 'valor': '1000'},
            {'categoria': self.infra.pk, 'mes': 1, 'valor': '200'},
        ])
        self.receita('1100', date(ANO, 1, 1), categoria=self.saas)
        self.despesa('260', date(ANO, 1, 1), categoria=self.infra)
        d = self.comparativo(p, 1)
        rec = self.grupo(d, 'receitas', self.saas.pk)['mes']
        desp = self.grupo(d, 'despesas', self.infra.pk)['mes']
        self.assertEqual((rec['desvio'], rec['desvio_pct'], rec['favoravel']), (D('100'), D('10.00'), True))
        self.assertEqual((desp['desvio'], desp['desvio_pct'], desp['favoravel']), (D('60'), D('30.00'), False))
        self.assertFalse(rec['alerta'])
        self.assertTrue(desp['alerta'])  # 30% > limite padrão 10%
        self.assertFalse(self.grupo(self.comparativo(p, 1, limite=50), 'despesas', self.infra.pk)['mes']['alerta'])
        res = d['totais']['resultado']['mes']
        self.assertEqual((res['planejado'], res['realizado'], res['favoravel']), (D('800'), D('840'), True))

    def test_receita_abaixo_do_plano_e_desfavoravel(self):
        p = self.plano()
        self.grade(p, [{'categoria': self.saas.pk, 'mes': 2, 'valor': '1000'}])
        self.receita('500', date(ANO, 2, 1), categoria=self.saas)
        m = self.grupo(self.comparativo(p, 2), 'receitas', self.saas.pk)['mes']
        self.assertEqual((m['desvio_pct'], m['favoravel'], m['alerta']), (D('-50.00'), False, True))

    def test_planejado_zero_tem_pct_nulo(self):
        p = self.plano()
        self.receita('50', date(ANO, 3, 1), categoria=self.saas)
        m = self.grupo(self.comparativo(p, 3), 'receitas', self.saas.pk)['mes']
        self.assertIsNone(m['desvio_pct'])
        self.assertTrue(m['favoravel'])

    def test_acumulado_e_ano(self):
        p = self.plano()
        self.grade(p, [{'categoria': self.infra.pk, 'mes': m, 'valor': '100'} for m in range(1, 13)])
        self.despesa('90', date(ANO, 1, 1), categoria=self.infra)
        self.despesa('120', date(ANO, 2, 1), categoria=self.infra)
        g = self.grupo(self.comparativo(p, 2), 'despesas', self.infra.pk)
        self.assertEqual((g['acumulado']['planejado'], g['acumulado']['realizado']), (D('200'), D('210')))
        self.assertEqual((g['ano']['planejado'], g['ano']['realizado']), (D('1200'), D('210')))


class PlanoTest(Base):
    def test_cria_com_versao_sequencial(self):
        self.assertEqual(self.plano().versao, 1)
        self.assertEqual(self.plano().versao, 2)
        self.assertEqual(self.plano(ANO + 1).versao, 1)

    def test_grade_grava_atualiza_e_valida(self):
        p = self.plano()
        r = self.grade(p, [
            {'categoria': self.combustivel.pk, 'subcategoria': self.moto.pk, 'mes': 1, 'valor': '10.555'},
            {'categoria': self.infra.pk, 'mes': 1, 'valor': '0'},
        ])
        self.assertEqual(r.status_code, 200, r.data)
        item = PlanoOrcamentarioItem.objects.get(plano=p, subcategoria=self.moto)
        self.assertEqual(item.valor_planejado, D('10.56'))
        self.assertFalse(PlanoOrcamentarioItem.objects.filter(plano=p, categoria=self.infra).exists())
        self.grade(p, [{'categoria': self.combustivel.pk, 'subcategoria': self.moto.pk, 'mes': 1, 'valor': '20'}])
        self.assertEqual(PlanoOrcamentarioItem.objects.filter(plano=p, is_active=True).count(), 1)
        item.refresh_from_db()
        self.assertEqual(item.valor_planejado, D('20'))
        for ruim in (
            {'categoria': self.infra.pk, 'subcategoria': self.moto.pk, 'mes': 1, 'valor': '1'},
            {'categoria': self.infra.pk, 'mes': 13, 'valor': '1'},
            {'categoria': self.infra.pk, 'mes': 1, 'valor': '-1'},
            {'categoria': 99999, 'mes': 1, 'valor': '1'},
        ):
            self.assertEqual(self.grade(p, [ruim]).status_code, 400, ruim)

    def test_grade_soma_subcategorias_na_categoria(self):
        p = self.plano()
        r = self.grade(p, [
            {'categoria': self.combustivel.pk, 'subcategoria': self.moto.pk, 'mes': 4, 'valor': '10'},
            {'categoria': self.combustivel.pk, 'subcategoria': self.carro.pk, 'mes': 4, 'valor': '15'},
            {'categoria': self.combustivel.pk, 'mes': 4, 'valor': '5'},
        ])
        g = next(g for g in r.data['grupos'] if g['categoria_id'] == self.combustivel.pk)
        self.assertEqual(g['valores'][3], D('30'))
        self.assertEqual(r.data['totais']['despesas']['total'], D('30'))
        self.assertEqual(r.data['totais']['resultado']['total'], D('-30'))

    def test_aprovado_e_imutavel(self):
        p = self.plano()
        self.grade(p, [{'categoria': self.infra.pk, 'mes': 1, 'valor': '100'}])
        self.assertEqual(self.client.post(self.url(p, 'aprovar')).status_code, 200)
        self.assertEqual(self.grade(p, [{'categoria': self.infra.pk, 'mes': 1, 'valor': '1'}]).status_code, 400)
        self.assertEqual(self.client.post(self.url(p, 'reajustar'), {'percentual': 5}, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.url(p, 'copiar-realizado'), {}, format='json').status_code, 400)
        self.assertEqual(self.client.patch(self.url(p, 'detail'), {'descricao': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(self.url(p, 'aprovar')).status_code, 400)
        self.assertEqual(self.client.delete(self.url(p, 'detail')).status_code, 400)
        self.assertEqual(PlanoOrcamentarioItem.objects.get(plano=p).valor_planejado, D('100'))

    def test_nova_versao_copia_e_aprovar_arquiva_anterior(self):
        p1 = self.plano()
        self.grade(p1, [{'categoria': self.infra.pk, 'mes': 1, 'valor': '100'}])
        self.client.post(self.url(p1, 'aprovar'))
        r = self.client.post(self.url(p1, 'nova-versao'))
        self.assertEqual(r.status_code, 201)
        p2 = PlanoOrcamentario.objects.get(pk=r.data['id'])
        self.assertEqual((p2.versao, p2.status), (2, 'RASCUNHO'))
        self.assertEqual(PlanoOrcamentarioItem.objects.get(plano=p2).valor_planejado, D('100'))
        self.grade(p2, [{'categoria': self.infra.pk, 'mes': 1, 'valor': '150'}])
        self.client.post(self.url(p2, 'aprovar'))
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual((p1.status, p2.status), ('ARQUIVADO', 'APROVADO'))
        self.assertEqual(PlanoOrcamentarioItem.objects.get(plano=p1).valor_planejado, D('100'))

    def test_banco_garante_um_aprovado_por_ano(self):
        PlanoOrcamentario.objects.create(ano=ANO, versao=1, status='APROVADO')
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlanoOrcamentario.objects.create(ano=ANO, versao=2, status='APROVADO')

    def test_copiar_realizado_do_ano_anterior(self):
        self.despesa('80', date(ANO - 1, 7, 1), categoria=self.infra)
        self.despesa('9', date(ANO - 1, 7, 1), categoria=None)
        self.receita('500', date(ANO - 1, 7, 1), categoria=self.saas)
        p = self.plano()
        self.grade(p, [{'categoria': self.saas.pk, 'mes': 1, 'valor': '777'}])
        r = self.client.post(self.url(p, 'copiar-realizado'), {}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        val = {(i.categoria_id, i.mes): i.valor_planejado for i in p.itens.filter(is_active=True)}
        self.assertEqual(val[(self.infra.pk, 7)], D('80'))
        self.assertEqual(val[(self.saas.pk, 7)], D('500'))
        self.assertEqual(val[(self.saas.pk, 1)], D('0'))  # substitui a grade

    def test_reajuste_percentual_por_lado(self):
        p = self.plano()
        self.grade(p, [
            {'categoria': self.saas.pk, 'mes': 1, 'valor': '1000'},
            {'categoria': self.infra.pk, 'mes': 1, 'valor': '100.10'},
        ])
        r = self.client.post(self.url(p, 'reajustar'), {'percentual': '10', 'lado': 'SAIDA'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        val = {i.categoria_id: i.valor_planejado for i in p.itens.all()}
        self.assertEqual((val[self.saas.pk], val[self.infra.pk]), (D('1000'), D('110.11')))
        self.assertEqual(self.client.post(self.url(p, 'reajustar'), {'percentual': '-100'}, format='json').status_code, 400)

    def test_soft_delete(self):
        p = self.plano()
        self.grade(p, [{'categoria': self.infra.pk, 'mes': 1, 'valor': '1'}])
        self.assertEqual(self.client.delete(self.url(p, 'detail')).status_code, 204)
        self.assertTrue(PlanoOrcamentario.objects.filter(pk=p.pk, is_active=False).exists())
        self.assertFalse(PlanoOrcamentarioItem.objects.filter(plano=p, is_active=True).exists())
        self.assertEqual(self.client.get(self.url(p, 'detail')).status_code, 404)
        self.assertEqual(self.plano().versao, 1)  # versão do plano excluído pode ser reaproveitada


class PermissaoTest(Base):
    def test_contabilidade_le_mas_nao_grava(self):
        p = self.plano()
        self.client.force_authenticate(self.cont)
        self.assertEqual(self.client.get(reverse('planos-orcamentarios-list')).status_code, 200)
        self.assertEqual(self.client.get(self.url(p, 'grade')).status_code, 200)
        self.assertEqual(self.client.get(self.url(p, 'comparativo')).status_code, 200)
        self.assertEqual(self.grade(p, []).status_code, 403)
        self.assertEqual(self.client.post(self.url(p, 'aprovar')).status_code, 403)
        self.assertEqual(self.client.post(reverse('planos-orcamentarios-list'), {'ano': ANO}).status_code, 403)

    def test_financeiro_grava(self):
        self.client.force_authenticate(self.fin)
        p = self.plano()
        self.assertEqual(self.grade(p, [{'categoria': self.infra.pk, 'mes': 1, 'valor': '1'}]).status_code, 200)

    def test_operacional_e_anonimo_bloqueados(self):
        p = self.plano()
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.get(self.url(p, 'comparativo')).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(reverse('planos-orcamentarios-list')).status_code, 401)

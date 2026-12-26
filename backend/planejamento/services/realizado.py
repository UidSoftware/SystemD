"""Única porta de leitura do realizado para o planejamento.

Regime de COMPETÊNCIA (referencia_mes), com exatamente os filtros do DRE
(financeiro/views.py::dre):
  - Receita: status=RECEBIDO, is_active=True
  - Despesa: status=PAGO, is_active=True, estornado=False
Valor: valor_liquido (bruto − desconto). A soma das receitas do mês bate com
a "Receita Líquida" do DRE e a das despesas com "Total Despesas".

Aporte e transferência entre contas não são Receita/Despesa, então já ficam
fora por construção (nunca entram no DRE, e aqui também não).

Este módulo só lê. Para levar o app a outro sistema (UidCore etc.), basta
trocar esta camada.
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Sum

from financeiro.models import Despesa, Receita

ENTRADA = 'ENTRADA'
SAIDA = 'SAIDA'


def _querysets(ano):
    receitas = Receita.objects.filter(
        referencia_mes__year=ano, status='RECEBIDO', is_active=True,
    )
    despesas = Despesa.objects.filter(
        referencia_mes__year=ano, status='PAGO', is_active=True, estornado=False,
    )
    return receitas, despesas


def realizado_por_mes(ano):
    """{(lado, categoria_id|None, subcategoria_id|None, mes): Decimal}

    lado vem do model (Receita = ENTRADA, Despesa = SAIDA), não do tipo da
    categoria: se alguém classificou uma receita numa categoria de saída, o
    valor continua do lado das receitas, igual ao DRE.
    """
    resultado = defaultdict(lambda: Decimal('0'))
    receitas, despesas = _querysets(ano)
    for lado, qs in ((ENTRADA, receitas), (SAIDA, despesas)):
        linhas = (
            qs.values('categoria_id', 'subcategoria_id', 'referencia_mes__month')
            .annotate(total=Sum('valor_liquido'))
        )
        for l in linhas:
            sub = l['subcategoria_id']
            # Subcategoria que não pertence à categoria do lançamento (dado
            # inconsistente) cai na linha geral da categoria em vez de sumir.
            chave = (lado, l['categoria_id'], sub, l['referencia_mes__month'])
            resultado[chave] += l['total'] or Decimal('0')
    return _corrigir_subcategorias_orfas(resultado)


def _corrigir_subcategorias_orfas(resultado):
    from financeiro.models import SubCategoria

    subs = {(lado, cat, sub) for (lado, cat, sub, _m) in resultado if sub is not None}
    if not subs:
        return dict(resultado)
    dono = dict(
        SubCategoria.objects.filter(pk__in={s for (_l, _c, s) in subs})
        .values_list('pk', 'categoria_id')
    )
    corrigido = defaultdict(lambda: Decimal('0'))
    for (lado, cat, sub, mes), valor in resultado.items():
        if sub is not None and dono.get(sub) != cat:
            sub = None
        corrigido[(lado, cat, sub, mes)] += valor
    return dict(corrigido)


def total_realizado(ano, meses):
    """{ENTRADA: Decimal, SAIDA: Decimal} somando os meses pedidos."""
    receitas, despesas = _querysets(ano)
    meses = list(meses)
    return {
        ENTRADA: receitas.filter(referencia_mes__month__in=meses).aggregate(v=Sum('valor_liquido'))['v'] or Decimal('0'),
        SAIDA: despesas.filter(referencia_mes__month__in=meses).aggregate(v=Sum('valor_liquido'))['v'] or Decimal('0'),
    }

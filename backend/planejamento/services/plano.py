"""Operações de escrita do plano: gravar a grade, aprovar, nova versão,
copiar realizado e reajustar. Tudo atômico e só em plano RASCUNHO (exceto
aprovar e nova versão, que têm regra própria)."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from financeiro.models import Categoria, SubCategoria

from ..models import PlanoOrcamentario, PlanoOrcamentarioItem, StatusPlano
from .realizado import realizado_por_mes

CENT = Decimal('0.01')


class PlanoBloqueado(Exception):
    """Plano aprovado/arquivado é imutável: alterar = nova versão."""


class DadosInvalidos(Exception):
    pass


def _exigir_rascunho(plano):
    if plano.status != StatusPlano.RASCUNHO:
        raise PlanoBloqueado(
            'Plano aprovado ou arquivado não pode ser alterado. Crie uma nova versão para revisar.'
        )


def proxima_versao(ano):
    atual = PlanoOrcamentario.objects.filter(ano=ano, is_active=True).aggregate(v=Max('versao'))['v']
    return (atual or 0) + 1


def _upsert(plano, valores):
    """valores: {(categoria_id, subcategoria_id|None, mes): Decimal}"""
    existentes = {
        (i.categoria_id, i.subcategoria_id, i.mes): i
        for i in plano.itens.filter(is_active=True)
    }
    criar, atualizar = [], []
    for chave, valor in valores.items():
        item = existentes.get(chave)
        if item is None:
            if valor:
                cat, sub, mes = chave
                criar.append(PlanoOrcamentarioItem(
                    plano=plano, categoria_id=cat, subcategoria_id=sub, mes=mes, valor_planejado=valor,
                ))
        elif item.valor_planejado != valor:
            item.valor_planejado = valor
            item.updated_at = timezone.now()  # bulk_update não dispara auto_now
            atualizar.append(item)
    if criar:
        PlanoOrcamentarioItem.objects.bulk_create(criar)
    if atualizar:
        PlanoOrcamentarioItem.objects.bulk_update(atualizar, ['valor_planejado', 'updated_at'])
    return len(criar), len(atualizar)


def _validar_itens(itens):
    """itens: lista de {categoria, subcategoria, mes, valor} vinda da API."""
    if not isinstance(itens, list):
        raise DadosInvalidos('Envie "itens" como lista.')
    cats = set(Categoria.objects.values_list('pk', flat=True))
    subs = dict(SubCategoria.objects.values_list('pk', 'categoria_id'))
    valores = {}
    for n, it in enumerate(itens, start=1):
        try:
            cat = int(it['categoria'])
            sub = it.get('subcategoria')
            sub = int(sub) if sub not in (None, '') else None
            mes = int(it['mes'])
            valor = Decimal(str(it.get('valor', '0') or '0')).quantize(CENT, ROUND_HALF_UP)
        except (KeyError, TypeError, ValueError, ArithmeticError):
            raise DadosInvalidos(f'Item {n}: categoria, mes e valor são obrigatórios e numéricos.')
        if cat not in cats:
            raise DadosInvalidos(f'Item {n}: categoria {cat} não existe.')
        if sub is not None and subs.get(sub) != cat:
            raise DadosInvalidos(f'Item {n}: subcategoria {sub} não pertence à categoria {cat}.')
        if not 1 <= mes <= 12:
            raise DadosInvalidos(f'Item {n}: mês deve ser de 1 a 12.')
        if valor < 0:
            raise DadosInvalidos(f'Item {n}: valor planejado não pode ser negativo.')
        valores[(cat, sub, mes)] = valor
    return valores


def gravar_grade(plano, itens):
    _exigir_rascunho(plano)
    valores = _validar_itens(itens)
    with transaction.atomic():
        plano = PlanoOrcamentario.objects.select_for_update().get(pk=plano.pk)
        _exigir_rascunho(plano)
        return _upsert(plano, valores)


def aprovar(plano, usuario):
    with transaction.atomic():
        plano = PlanoOrcamentario.objects.select_for_update().get(pk=plano.pk)
        _exigir_rascunho(plano)
        # A versão aprovada anterior do mesmo ano vira histórico.
        PlanoOrcamentario.objects.filter(
            ano=plano.ano, status=StatusPlano.APROVADO, is_active=True,
        ).exclude(pk=plano.pk).update(status=StatusPlano.ARQUIVADO, updated_at=timezone.now())
        plano.status = StatusPlano.APROVADO
        plano.aprovado_em = timezone.now()
        plano.aprovado_por = usuario
        plano.save(update_fields=['status', 'aprovado_em', 'aprovado_por', 'updated_at'])
    return plano


def nova_versao(plano, usuario):
    with transaction.atomic():
        novo = PlanoOrcamentario.objects.create(
            ano=plano.ano, versao=proxima_versao(plano.ano), status=StatusPlano.RASCUNHO,
            descricao=plano.descricao, created_by=usuario,
        )
        PlanoOrcamentarioItem.objects.bulk_create([
            PlanoOrcamentarioItem(
                plano=novo, categoria_id=i.categoria_id, subcategoria_id=i.subcategoria_id,
                mes=i.mes, valor_planejado=i.valor_planejado,
            )
            for i in plano.itens.filter(is_active=True)
        ])
    return novo


def copiar_realizado(plano, ano_base):
    """Substitui a grade inteira pelo realizado (competência) de ano_base,
    mês a mês. Lançamento sem categoria não tem onde ser planejado e fica de
    fora; lançamento cujo lado não bate com o tipo da categoria também (não
    dá pra planejar receita numa categoria de saída)."""
    _exigir_rascunho(plano)
    real = realizado_por_mes(ano_base)
    tipo_cat = dict(Categoria.objects.values_list('pk', 'tipo'))
    valores = {
        (i.categoria_id, i.subcategoria_id, i.mes): Decimal('0')
        for i in plano.itens.filter(is_active=True)
    }
    for (lado, cat, sub, mes), v in real.items():
        if cat is None or tipo_cat.get(cat) != lado:
            continue
        valores[(cat, sub, mes)] = valores.get((cat, sub, mes), Decimal('0')) + v
    with transaction.atomic():
        plano = PlanoOrcamentario.objects.select_for_update().get(pk=plano.pk)
        _exigir_rascunho(plano)
        return _upsert(plano, valores)


def reajustar(plano, percentual, lado=None):
    _exigir_rascunho(plano)
    try:
        pct = Decimal(str(percentual))
    except (ArithmeticError, ValueError):
        raise DadosInvalidos('Percentual inválido.')
    if pct <= -100:
        raise DadosInvalidos('Reajuste precisa ser maior que -100%.')
    if lado not in (None, '', 'ENTRADA', 'SAIDA'):
        raise DadosInvalidos('lado deve ser ENTRADA, SAIDA ou vazio (ambos).')
    fator = 1 + pct / 100
    with transaction.atomic():
        plano = PlanoOrcamentario.objects.select_for_update().get(pk=plano.pk)
        _exigir_rascunho(plano)
        itens = plano.itens.filter(is_active=True).select_related('categoria')
        if lado:
            itens = itens.filter(categoria__tipo=lado)
        atualizar = []
        for i in itens:
            i.valor_planejado = (i.valor_planejado * fator).quantize(CENT, ROUND_HALF_UP)
            i.updated_at = timezone.now()
            atualizar.append(i)
        PlanoOrcamentarioItem.objects.bulk_update(atualizar, ['valor_planejado', 'updated_at'])
    return len(atualizar)

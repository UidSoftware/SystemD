"""Monta a grade do planejado e o comparativo Planejado x Realizado."""
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from financeiro.models import Categoria, SubCategoria

from .realizado import ENTRADA, SAIDA, realizado_por_mes

ZERO = Decimal('0')
CENT = Decimal('0.01')
LIMITE_PADRAO = Decimal('10')
ORDEM_LADO = {ENTRADA: 0, SAIDA: 1}


def planejado_por_mes(plano):
    """{(lado, categoria_id, subcategoria_id, mes): Decimal} dos itens ativos."""
    out = defaultdict(lambda: ZERO)
    itens = plano.itens.filter(is_active=True).select_related('categoria')
    for it in itens:
        out[(it.categoria.tipo, it.categoria_id, it.subcategoria_id, it.mes)] += it.valor_planejado
    return dict(out)


def _estrutura(chaves_extras):
    """Linhas da grade: toda categoria/subcategoria ativa + qualquer chave
    (lado, cat, sub) que tenha valor planejado ou realizado, mesmo de
    categoria já desativada ou sem categoria."""
    cats = {c.pk: c for c in Categoria.objects.all()}
    subs = {s.pk: s for s in SubCategoria.objects.select_related('categoria')}

    chaves = set()
    for c in cats.values():
        if c.is_active:
            chaves.add((c.tipo, c.pk, None))
    for s in subs.values():
        if s.is_active and s.categoria.is_active:
            chaves.add((s.categoria.tipo, s.categoria_id, s.pk))
    chaves |= set(chaves_extras)

    grupos = defaultdict(list)
    for (lado, cat, sub) in chaves:
        grupos[(lado, cat)].append(sub)

    resultado = []
    for (lado, cat), sub_ids in grupos.items():
        c = cats.get(cat)
        tem_subs = any(s is not None for s in sub_ids)
        if None not in sub_ids:
            sub_ids.append(None)
        linhas = []
        for sub in sub_ids:
            if sub is None:
                nome = 'Geral (sem subcategoria)' if tem_subs else (c.nome if c else 'Sem categoria')
            else:
                nome = subs[sub].nome if sub in subs else f'Subcategoria #{sub}'
            linhas.append({'subcategoria_id': sub, 'nome': nome})
        linhas.sort(key=lambda l: (l['subcategoria_id'] is not None, l['nome'].lower()))
        resultado.append({
            'lado': lado,
            'categoria_id': cat,
            'categoria_nome': c.nome if c else 'Sem categoria',
            'categoria_ativa': bool(c and c.is_active),
            'tem_subcategorias': tem_subs,
            'linhas': linhas,
        })
    resultado.sort(key=lambda g: (ORDEM_LADO.get(g['lado'], 9), g['categoria_id'] is None, g['categoria_nome'].lower()))
    return resultado


def montar_grade(plano):
    plan = planejado_por_mes(plano)
    grupos = _estrutura({(l, c, s) for (l, c, s, _m) in plan})
    totais = {ENTRADA: [ZERO] * 12, SAIDA: [ZERO] * 12}
    for g in grupos:
        g_valores = [ZERO] * 12
        for linha in g['linhas']:
            valores = [plan.get((g['lado'], g['categoria_id'], linha['subcategoria_id'], m), ZERO) for m in range(1, 13)]
            linha['valores'] = valores
            linha['total'] = sum(valores, ZERO)
            g_valores = [a + b for a, b in zip(g_valores, valores)]
        g['valores'] = g_valores
        g['total'] = sum(g_valores, ZERO)
        if g['lado'] in totais:
            totais[g['lado']] = [a + b for a, b in zip(totais[g['lado']], g_valores)]
    resultado_mes = [r - d for r, d in zip(totais[ENTRADA], totais[SAIDA])]
    return {
        'grupos': [g for g in grupos if g['categoria_id'] is not None],
        'totais': {
            'receitas': {'valores': totais[ENTRADA], 'total': sum(totais[ENTRADA], ZERO)},
            'despesas': {'valores': totais[SAIDA], 'total': sum(totais[SAIDA], ZERO)},
            'resultado': {'valores': resultado_mes, 'total': sum(resultado_mes, ZERO)},
        },
    }


def metrica(planejado, realizado, lado, limite=LIMITE_PADRAO):
    """Desvio = realizado − planejado. Favorável depende do lado: receita acima
    do plano é bom, despesa acima do plano é ruim. Resultado segue a receita."""
    desvio = realizado - planejado
    pct = (desvio / planejado * 100).quantize(CENT, ROUND_HALF_UP) if planejado else None
    favoravel = desvio <= 0 if lado == SAIDA else desvio >= 0
    if favoravel or desvio == 0:
        alerta = False
    elif pct is None:
        alerta = True  # saiu dinheiro (ou faltou receita) sem nada planejado
    else:
        alerta = abs(pct) > limite
    return {
        'planejado': planejado, 'realizado': realizado, 'desvio': desvio,
        'desvio_pct': pct, 'favoravel': favoravel, 'alerta': alerta,
    }


def _soma(d, lado, cat, sub, meses):
    return sum((d.get((lado, cat, sub, m), ZERO) for m in meses), ZERO)


def montar_comparativo(plano, mes, limite=LIMITE_PADRAO):
    plan = planejado_por_mes(plano)
    real = realizado_por_mes(plano.ano)
    extras = {(l, c, s) for (l, c, s, _m) in plan} | {(l, c, s) for (l, c, s, _m) in real}
    grupos = _estrutura(extras)

    periodos = {
        'mes': [mes],
        'acumulado': list(range(1, mes + 1)),
        'ano': list(range(1, 13)),
    }

    totais = {lado: {p: [ZERO, ZERO] for p in periodos} for lado in (ENTRADA, SAIDA)}
    saida = []
    for g in grupos:
        lado, cat = g['lado'], g['categoria_id']
        g_soma = {p: [ZERO, ZERO] for p in periodos}
        linhas = []
        for linha in g['linhas']:
            sub = linha['subcategoria_id']
            item = {'subcategoria_id': sub, 'nome': linha['nome']}
            vazio = True
            for p, meses in periodos.items():
                pl, re = _soma(plan, lado, cat, sub, meses), _soma(real, lado, cat, sub, meses)
                if p == 'ano':
                    vazio = not pl and not re
                item[p] = metrica(pl, re, lado, limite)
                g_soma[p][0] += pl
                g_soma[p][1] += re
            if vazio and sub is not None:
                continue  # subcategoria sem plano nem realizado no ano: não polui a tela
            linhas.append(item)
        g_out = {k: g[k] for k in ('lado', 'categoria_id', 'categoria_nome', 'categoria_ativa', 'tem_subcategorias')}
        for p in periodos:
            g_out[p] = metrica(g_soma[p][0], g_soma[p][1], lado, limite)
            totais[lado][p][0] += g_soma[p][0]
            totais[lado][p][1] += g_soma[p][1]
        g_out['linhas'] = linhas if any(l['subcategoria_id'] is not None for l in linhas) else []
        saida.append(g_out)

    tot = {}
    for nome, lado in (('receitas', ENTRADA), ('despesas', SAIDA)):
        tot[nome] = {p: metrica(*totais[lado][p], lado, limite) for p in periodos}
    tot['resultado'] = {
        p: metrica(
            totais[ENTRADA][p][0] - totais[SAIDA][p][0],
            totais[ENTRADA][p][1] - totais[SAIDA][p][1],
            ENTRADA, limite,
        ) for p in periodos
    }
    return {
        'plano': {'id': plano.pk, 'ano': plano.ano, 'versao': plano.versao, 'status': plano.status},
        'mes': mes,
        'limite_pct': limite,
        'regime': 'competencia',
        'receitas': [g for g in saida if g['lado'] == ENTRADA],
        'despesas': [g for g in saida if g['lado'] == SAIDA],
        'totais': tot,
    }

"""Management command: conciliar_extrato."""
import re
from datetime import datetime, date, timedelta
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from financeiro.models import (
    Aporte, Categoria, Conta, ConciliacaoExtrato, Despesa, ItemConciliacao,
    LivroCaixa, PadraoSeguroConciliacao, Receita, TipoLancamento,
)
from financeiro.parsers import (
    extrair_texto_pdf, inferir_categoria_descricao, parse_btg, parse_c6, parse_c6_fatura,
)


class Command(BaseCommand):
    help = 'Concilia extrato bancário PDF com o LivroCaixa do SystemD.'

    def add_arguments(self, parser):
        parser.add_argument('--arquivo', required=True, help='Caminho para o PDF do extrato')
        parser.add_argument('--conta',   required=True, help='Nome da conta (C6 ou BTG)')
        parser.add_argument('--mes',     default=None,  help='Período YYYY-MM (inferido do nome do arquivo se omitido)')
        parser.add_argument('--criar',   action='store_true', help='Criar lançamentos faltantes no sistema (modo manual — use com cuidado)')
        parser.add_argument('--auto',    action='store_true', help='Modo seguro: assenta pendentes e cria só por padrão aprovado')
        parser.add_argument('--senha',   default='609393', help='Senha do PDF (padrão: 609393)')

    def handle(self, *args, **options):
        arquivo    = options['arquivo']
        nome_conta = options['conta'].upper()
        mes_str    = options['mes']
        criar      = options['criar']
        auto       = options['auto']
        senha      = options['senha']

        # Resolve conta
        try:
            conta = Conta.objects.get(nome__iexact=nome_conta, is_active=True)
        except Conta.DoesNotExist:
            raise CommandError(f'Conta "{nome_conta}" não encontrada.')

        # Infere período
        if mes_str:
            try:
                periodo = datetime.strptime(mes_str + '-01', '%Y-%m-%d').date()
            except ValueError:
                raise CommandError(f'Formato inválido para --mes: use YYYY-MM')
        else:
            m = re.search(r'(\d{4})-(\d{2})', Path(arquivo).name)
            if m:
                periodo = date(int(m.group(1)), int(m.group(2)), 1)
            else:
                raise CommandError('Não foi possível inferir o mês. Use --mes YYYY-MM.')

        self.stdout.write(f'\n📄 Processando: {Path(arquivo).name}')
        self.stdout.write(f'   Conta : {conta.nome}')
        self.stdout.write(f'   Período: {periodo.strftime("%m/%Y")}\n')

        self.executar(arquivo, conta, periodo, senha, criar=criar, auto=auto)

    def executar(self, arquivo, conta, periodo, senha='609393', criar=False, auto=False):
        """Núcleo da conciliação — usado pelo comando (watchdog do Dropbox) E
        pela tela (ConciliacaoViewSet upload/processar). Antes a tela tinha uma
        cópia própria que ficou para trás: lia fatura de cartão com o parser de
        conta corrente e filtrava estornado=False (achado real 05/12/2026).
        Uma lógica só — correção aqui vale para os dois caminhos."""
        nome_conta = conta.nome.upper()

        # Extrai texto do PDF
        try:
            texto = extrair_texto_pdf(arquivo, senha=senha)
        except Exception as e:
            raise CommandError(f'Erro ao ler PDF: {e}')

        # Parseia de acordo com o TIPO de documento — extrato de conta
        # corrente (parse_c6/parse_btg) e fatura de cartão (parse_c6_fatura)
        # têm layouts completamente diferentes, não dá pra decidir só pelo
        # nome do banco. tipo=CARTEIRA é sempre fatura.
        ano = periodo.year
        eh_fatura_cartao = conta.tipo == 'CARTEIRA'
        if eh_fatura_cartao:
            transacoes_banco = parse_c6_fatura(texto, ano=ano)
        elif 'C6' in nome_conta:
            transacoes_banco = parse_c6(texto, ano=ano)
        else:
            transacoes_banco = parse_btg(texto, ano=ano)

        if eh_fatura_cartao:
            # Fatura de cartão pode listar compra de mês anterior ao
            # vencimento (settlement internacional atrasado é comum — ver
            # parse_c6_fatura) — filtrar por mês do período descartaria
            # transação real. A janela de comparação com o sistema segue as
            # próprias datas encontradas na fatura (±1 dia de tolerância),
            # não o mês do arquivo — pega certo mesmo quando a fatura cruza
            # meses, e não arrasta pra dentro lançamentos do mês do período
            # que não têm nada a ver com essa fatura específica.
            if transacoes_banco:
                datas = [t['data'] for t in transacoes_banco]
                primeiro_dia = min(datas) - timedelta(days=1)
                ultimo_dia   = max(datas) + timedelta(days=2)
            else:
                # Fatura sem transações (R$0,00) — nada foi faturado NESTE
                # ciclo ainda; não é o mesmo que "mês sem atividade". O
                # settlement internacional atrasado pode faturar tudo junto
                # num ciclo futuro (achado real: compras de mar/abr só
                # apareceram faturadas em maio). Comparar contra o mês
                # inteiro do Livro Caixa aqui criaria falso "Faltando banco"
                # pra compra que já está certa, só ainda não foi cobrada —
                # janela vazia de propósito (gte==lt não retorna nada).
                primeiro_dia = periodo
                ultimo_dia = periodo
        else:
            # Extrato de conta corrente: transações realmente pertencem ao
            # mês do arquivo — filtra fora qualquer ruído de borda de mês.
            transacoes_banco = [
                t for t in transacoes_banco
                if t['data'].year == periodo.year and t['data'].month == periodo.month
            ]

            primeiro_dia = periodo
            if periodo.month == 12:
                ultimo_dia = date(periodo.year + 1, 1, 1)
            else:
                ultimo_dia = date(periodo.year, periodo.month + 1, 1)

        self.stdout.write(f'   Transações no extrato: {len(transacoes_banco)}')

        # Busca lançamentos no sistema na janela definida acima.
        # NÃO filtra estornado=False aqui: um lançamento estornado ainda é
        # dinheiro real que passou pela conta (saiu e voltou) — o extrato do
        # banco mostra as duas pontas como transações reais, então a
        # conciliação também precisa considerar as duas, senão o par vira
        # falso "Faltando sistema" mesmo já lançado corretamente (achado
        # real: Despesa+Estorno "VPS Integrator" de 03/03/2026, filtrados
        # daqui e aparecendo como se nunca tivessem sido registrados).
        # `estornado=False` continua fazendo sentido em consultas de saldo/
        # DRE (regime de competência), só não aqui, que é conciliação de
        # caixa de verdade.
        lancamentos_sistema = list(
            LivroCaixa.objects.filter(
                conta=conta,
                data__gte=primeiro_dia,
                data__lt=ultimo_dia,
            ).order_by('data', 'created_at')
        )

        self.stdout.write(f'   Lançamentos no sistema: {len(lancamentos_sistema)}\n')

        # Matching por data + valor + tipo (tolerância ±1 dia)
        usados_sistema = set()
        itens = []

        for t in transacoes_banco:
            match = None
            for i, lc in enumerate(lancamentos_sistema):
                if i in usados_sistema:
                    continue
                diff_dias = abs((lc.data - t['data']).days)
                if diff_dias <= 1 and lc.valor == t['valor'] and lc.tipo == t['tipo']:
                    match = lc
                    usados_sistema.add(i)
                    break

            if match:
                itens.append({
                    'data_banco': t['data'],
                    'descricao_banco': t['descricao'],
                    'valor': t['valor'],
                    'tipo': t['tipo'],
                    'status': 'CONCILIADO',
                    'lancamento_lc': match,
                })
            else:
                itens.append({
                    'data_banco': t['data'],
                    'descricao_banco': t['descricao'],
                    'valor': t['valor'],
                    'tipo': t['tipo'],
                    'status': 'FALTANDO_SISTEMA',
                    'lancamento_lc': None,
                })

        # Lançamentos no sistema sem match no banco
        for i, lc in enumerate(lancamentos_sistema):
            if i not in usados_sistema:
                itens.append({
                    'data_banco': lc.data,
                    'descricao_banco': lc.descricao,
                    'valor': lc.valor,
                    'tipo': lc.tipo,
                    'status': 'FALTANDO_BANCO',
                    'lancamento_lc': lc,
                })

        conciliados      = [x for x in itens if x['status'] == 'CONCILIADO']
        faltando_sistema = [x for x in itens if x['status'] == 'FALTANDO_SISTEMA']
        faltando_banco   = [x for x in itens if x['status'] == 'FALTANDO_BANCO']

        # Totais
        total_banco   = sum(t['valor'] for t in transacoes_banco if t['tipo'] == 'ENTRADA') - \
                        sum(t['valor'] for t in transacoes_banco if t['tipo'] == 'SAIDA')
        total_sistema = sum(lc.valor for lc in lancamentos_sistema if lc.tipo == 'ENTRADA') - \
                        sum(lc.valor for lc in lancamentos_sistema if lc.tipo == 'SAIDA')

        # Salva no banco
        with transaction.atomic():
            conc = ConciliacaoExtrato.objects.create(
                conta=conta,
                arquivo=arquivo,
                periodo=periodo,
                status='COM_DIVERGENCIAS' if (faltando_sistema or faltando_banco) else 'PROCESSADO',
                total_banco=total_banco,
                total_sistema=total_sistema,
                divergencias=len(faltando_sistema) + len(faltando_banco),
            )

            for item in itens:
                ItemConciliacao.objects.create(
                    conciliacao=conc,
                    data_banco=item['data_banco'],
                    descricao_banco=item['descricao_banco'],
                    valor=item['valor'],
                    tipo=item['tipo'],
                    status=item['status'],
                    lancamento_lc=item['lancamento_lc'],
                )

            if criar:
                self._criar_lancamentos(faltando_sistema, conta, conc)

            if auto:
                self._auto_processar(faltando_sistema, conta, conc)

        # Relatório
        self.stdout.write(f'✅ Conciliados      : {len(conciliados)}')
        self.stdout.write(f'❌ Faltando sistema : {len(faltando_sistema)}')
        self.stdout.write(f'⚠️  Faltando banco   : {len(faltando_banco)}\n')
        self.stdout.write(f'   Total banco    : R$ {total_banco:,.2f}')
        self.stdout.write(f'   Total sistema  : R$ {total_sistema:,.2f}')
        self.stdout.write(f'   Diferença      : R$ {(total_banco - total_sistema):,.2f}\n')

        if faltando_sistema:
            self.stdout.write('--- Faltando no sistema ---')
            for item in faltando_sistema:
                sinal = '+' if item['tipo'] == 'ENTRADA' else '-'
                self.stdout.write(f"  {item['data_banco'].strftime('%d/%m')}  {sinal}R${item['valor']:,.2f}  {item['descricao_banco'][:60]}")

        if faltando_banco:
            self.stdout.write('--- Faltando no banco ---')
            for item in faltando_banco:
                sinal = '+' if item['tipo'] == 'ENTRADA' else '-'
                self.stdout.write(f"  {item['data_banco'].strftime('%d/%m')}  {sinal}R${item['valor']:,.2f}  {item['descricao_banco'][:60]}")

        self.stdout.write(f'\n🆔 Conciliação ID: {conc.id}\n')
        return conc

    def _padrao_entrada_financeira(self, descricao):
        """
        True se a descrição bater com um PadraoSeguroConciliacao de ENTRADA
        marcado como natureza=RECEITA_FINANCEIRA (ex: rendimento de conta
        remunerada) — nesse caso o lançamento deve virar Receita, não Aporte.
        Aporte é capital (Patrimônio Líquido); rendimento é receita financeira
        (entra no DRE). Confundir os dois distorce o resultado do negócio.
        """
        desc_lower = descricao.lower()
        padroes_financeiros = PadraoSeguroConciliacao.objects.filter(
            tipo='ENTRADA', natureza='RECEITA_FINANCEIRA', is_active=True,
        ).values_list('descricao_padrao', flat=True)
        return any(p.lower() in desc_lower for p in padroes_financeiros)

    def _criar_lancamentos(self, faltando, conta, conc):
        """Modo --criar: cria lançamentos para TUDO faltando. Use com cuidado."""
        categoria_investimento = Categoria.objects.filter(nome__iexact='Investimento', tipo='ENTRADA').first()
        for item in faltando:
            try:
                if item['tipo'] == 'ENTRADA' and self._padrao_entrada_financeira(item['descricao_banco']):
                    Receita.objects.create(
                        conta=conta,
                        descricao=item['descricao_banco'][:255],
                        tipo='RECEITA_FINANCEIRA',
                        categoria=categoria_investimento,
                        valor_bruto=item['valor'],
                        vencimento=item['data_banco'],
                        recebimento=item['data_banco'],
                        status='RECEBIDO',
                    )
                elif item['tipo'] == 'ENTRADA':
                    Aporte.objects.create(
                        conta=conta,
                        descricao=item['descricao_banco'][:255],
                        valor=item['valor'],
                        data=item['data_banco'],
                        tipo='CAPITAL_SOCIAL',
                        responsavel='Conciliação manual',
                    )
                else:
                    # Tenta inferir categoria
                    cat_nome = inferir_categoria_descricao(item['descricao_banco'])
                    categoria = None
                    if cat_nome:
                        categoria = Categoria.objects.filter(nome__icontains=cat_nome).first()

                    Despesa.objects.create(
                        conta=conta,
                        descricao=item['descricao_banco'][:255],
                        valor_bruto=item['valor'],
                        vencimento=item['data_banco'],
                        pagamento=item['data_banco'],
                        status='PAGO',
                        tipo='VARIAVEL',
                        forma_pagamento='PIX',
                        categoria=categoria,
                    )

                # Marca item como confirmado
                ItemConciliacao.objects.filter(
                    conciliacao=conc,
                    data_banco=item['data_banco'],
                    valor=item['valor'],
                    tipo=item['tipo'],
                ).update(confirmado=True)

                self.stdout.write(f"  ✅ Criado: {item['descricao_banco'][:50]}")
            except Exception as e:
                self.stdout.write(f"  ❌ Erro ao criar {item['descricao_banco'][:40]}: {e}")

    def _auto_processar(self, faltando, conta, conc):
        """
        Modo --auto: processamento seguro em dois passos.

        Passo 1 - ASSENTAR PENDENTES:
            Para cada transação FALTANDO_SISTEMA, busca Receita/Despesa com
            status PENDENTE ou ATRASADO, valor_liquido igual e vencimento
            em ±3 dias da data da transação. Se encontrar, marca como recebido/pago.
            O signal do Django cria o LivroCaixa automaticamente.

        Passo 2 - CRIAR POR PADRÃO SEGURO:
            Para os que ainda sobrarem após o passo 1, verifica se a descrição
            bate com algum PadraoSeguroConciliacao is_active. Se sim, cria o
            lançamento. Se não, mantém como FALTANDO_SISTEMA para revisão humana.
        """
        pendentes_restantes = list(faltando)  # cópia para tracking
        assentados = 0
        criados_padrao = 0
        aguardando_revisao = 0

        # ── Passo 1: Assentar pendentes existentes ──────────────────────────

        for item in list(pendentes_restantes):
            data_banco = item['data_banco']
            valor      = item['valor']
            tipo       = item['tipo']

            data_min = data_banco - timedelta(days=3)
            data_max = data_banco + timedelta(days=3)

            if tipo == 'ENTRADA':
                # Busca Receita pendente com valor e vencimento compatíveis
                receita_qs = Receita.objects.filter(
                    conta=conta,
                    status__in=['PENDENTE', 'ATRASADO'],
                    valor_liquido=valor,
                    vencimento__range=(data_min, data_max),
                    is_active=True,
                ).order_by('vencimento')

                receita = receita_qs.first()
                if receita:
                    receita.status     = 'RECEBIDO'
                    receita.recebimento = data_banco
                    receita.save()  # signal cria LivroCaixa ENTRADA origem=RECEITA

                    # Recupera o LivroCaixa criado pelo signal para vincular ao item
                    lc = LivroCaixa.objects.filter(
                        conta=conta, origem='RECEITA', origem_id=receita.id,
                    ).order_by('-created_at').first()

                    ItemConciliacao.objects.filter(
                        conciliacao=conc,
                        data_banco=data_banco,
                        valor=valor,
                        tipo=tipo,
                        confirmado=False,
                    ).update(
                        confirmado=True,
                        status='CONCILIADO',
                        lancamento_lc=lc,
                    )

                    self.stdout.write(
                        f"  [AUTO-P1] Receita assentada: {receita.descricao[:50]} "
                        f"(R${valor:,.2f} em {data_banco})"
                    )
                    pendentes_restantes.remove(item)
                    assentados += 1

            elif tipo == 'SAIDA':
                # Busca Despesa pendente com valor e vencimento compatíveis
                despesa_qs = Despesa.objects.filter(
                    conta=conta,
                    status__in=['PENDENTE', 'ATRASADO'],
                    valor_liquido=valor,
                    vencimento__range=(data_min, data_max),
                    is_active=True,
                    estornado=False,
                ).order_by('vencimento')

                despesa = despesa_qs.first()
                if despesa:
                    despesa.status   = 'PAGO'
                    despesa.pagamento = data_banco
                    despesa.save()  # signal cria LivroCaixa SAIDA origem=DESPESA

                    lc = LivroCaixa.objects.filter(
                        conta=conta, origem='DESPESA', origem_id=despesa.id,
                    ).order_by('-created_at').first()

                    ItemConciliacao.objects.filter(
                        conciliacao=conc,
                        data_banco=data_banco,
                        valor=valor,
                        tipo=tipo,
                        confirmado=False,
                    ).update(
                        confirmado=True,
                        status='CONCILIADO',
                        lancamento_lc=lc,
                    )

                    self.stdout.write(
                        f"  [AUTO-P1] Despesa assentada: {despesa.descricao[:50]} "
                        f"(R${valor:,.2f} em {data_banco})"
                    )
                    pendentes_restantes.remove(item)
                    assentados += 1

        # ── Passo 2: Criar por padrão seguro ────────────────────────────────

        padroes_entrada = list(
            PadraoSeguroConciliacao.objects.filter(tipo='ENTRADA', is_active=True)
            .values_list('descricao_padrao', 'natureza')
        )
        padroes_saida = list(
            PadraoSeguroConciliacao.objects.filter(tipo='SAIDA', is_active=True)
            .values_list('descricao_padrao', flat=True)
        )
        categoria_investimento = Categoria.objects.filter(nome__iexact='Investimento', tipo='ENTRADA').first()

        for item in pendentes_restantes:
            descricao_lower = item['descricao_banco'].lower()
            tipo = item['tipo']

            natureza_match = None
            if tipo == 'ENTRADA':
                match = next(
                    ((desc, nat) for desc, nat in padroes_entrada if desc.lower() in descricao_lower),
                    None,
                )
                padrao_match = match[0] if match else None
                natureza_match = match[1] if match else None
            else:
                padrao_match = next(
                    (p for p in padroes_saida if p.lower() in descricao_lower),
                    None,
                )

            if padrao_match:
                try:
                    if tipo == 'ENTRADA' and natureza_match == 'RECEITA_FINANCEIRA':
                        lancamento_obj = Receita.objects.create(
                            conta=conta,
                            descricao=item['descricao_banco'][:255],
                            tipo='RECEITA_FINANCEIRA',
                            categoria=categoria_investimento,
                            valor_bruto=item['valor'],
                            vencimento=item['data_banco'],
                            recebimento=item['data_banco'],
                            status='RECEBIDO',
                        )
                    elif tipo == 'ENTRADA':
                        lancamento_obj = Aporte.objects.create(
                            conta=conta,
                            descricao=item['descricao_banco'][:255],
                            valor=item['valor'],
                            data=item['data_banco'],
                            tipo='CAPITAL_SOCIAL',
                            responsavel='Conciliação automática',
                        )
                    else:
                        cat_nome  = inferir_categoria_descricao(item['descricao_banco'])
                        categoria = None
                        if cat_nome:
                            categoria = Categoria.objects.filter(nome__icontains=cat_nome).first()

                        lancamento_obj = Despesa.objects.create(
                            conta=conta,
                            descricao=item['descricao_banco'][:255],
                            valor_bruto=item['valor'],
                            vencimento=item['data_banco'],
                            pagamento=item['data_banco'],
                            status='PAGO',
                            tipo='VARIAVEL',
                            forma_pagamento='PIX',
                            categoria=categoria,
                        )

                    ItemConciliacao.objects.filter(
                        conciliacao=conc,
                        data_banco=item['data_banco'],
                        valor=item['valor'],
                        tipo=tipo,
                        confirmado=False,
                    ).update(confirmado=True)

                    self.stdout.write(
                        f"  [AUTO-P2] Criado por padrão '{padrao_match[:30]}': "
                        f"{item['descricao_banco'][:40]} (R${item['valor']:,.2f})"
                    )
                    criados_padrao += 1
                except Exception as e:
                    self.stdout.write(
                        f"  [AUTO-P2] Erro ao criar {item['descricao_banco'][:40]}: {e}"
                    )
                    aguardando_revisao += 1
            else:
                self.stdout.write(
                    f"  [AUTO-P2] Sem padrão — aguarda revisão humana: "
                    f"{item['descricao_banco'][:50]} (R${item['valor']:,.2f})"
                )
                aguardando_revisao += 1

        # Atualiza status da conciliação
        restantes_nao_confirmados = conc.itens.filter(
            status='FALTANDO_SISTEMA', confirmado=False,
        ).count()
        faltando_banco_count = conc.itens.filter(status='FALTANDO_BANCO').count()

        if restantes_nao_confirmados == 0 and faltando_banco_count == 0:
            conc.status = 'PROCESSADO'
        else:
            conc.status = 'COM_DIVERGENCIAS'
        conc.divergencias = restantes_nao_confirmados + faltando_banco_count
        conc.save(update_fields=['status', 'divergencias'])

        self.stdout.write(f'\n--- Resultado --auto ---')
        self.stdout.write(f'  Pendentes assentados : {assentados}')
        self.stdout.write(f'  Criados por padrão   : {criados_padrao}')
        self.stdout.write(f'  Aguardando revisão   : {aguardando_revisao}')

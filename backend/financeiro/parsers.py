"""Parsers de extrato bancário para conciliação automática."""
import re
import subprocess
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path


def extrair_texto_pdf(caminho: str, senha: str = '609393') -> str:
    try:
        import pikepdf
    except ImportError:
        raise RuntimeError('pikepdf não instalado: pip install pikepdf')

    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
        tmp_path = tmp.name

    pdf = pikepdf.open(caminho, password=senha)
    pdf.save(tmp_path)
    pdf.close()

    resultado = subprocess.run(
        ['pdftotext', '-layout', tmp_path, '-'],
        capture_output=True, text=True
    )
    Path(tmp_path).unlink(missing_ok=True)
    return resultado.stdout


def _parse_valor(s: str) -> tuple[Decimal, str]:
    """Retorna (valor_absoluto, tipo)."""
    s = s.strip()
    negativo = s.startswith('-')
    limpo = re.sub(r'[R$\s\-]', '', s).replace('.', '').replace(',', '.')
    val = Decimal(limpo)
    tipo = 'SAIDA' if negativo else 'ENTRADA'
    return val, tipo


def parse_c6(texto: str, ano: int | None = None) -> list[dict]:
    """
    Parseia extrato C6 em formato texto.
    Retorna lista de {data, descricao, valor, tipo}.
    Formato esperado: DD/MM  DD/MM  (Entrada|Saída) ...  -R$ valor
    """
    if ano is None:
        ano = datetime.now().year

    resultados = []
    # Padrão: DD/MM  DD/MM  Tipo...  -?R$ 1.234,56
    # Tipo pode ser Entrada/Saída, mas o C6 também rotula linhas reais como
    # "Pagamento" (ex: PGTO FAT CARTAO) e "Outros" (ex: aplicação CDB) —
    # sem reconhecer essas palavras a linha inteira era ignorada e a
    # transação nunca aparecia na conciliação, mesmo sendo dinheiro real
    # saindo da conta.
    padrao = re.compile(
        r'(\d{2}/\d{2})\s+\d{2}/\d{2}\s+'
        r'(Entrada|Sa[ií]da|Pagamento|Outros)\s+\S+'  # tipo + primeira palavra da desc
        r'(.+?)'                               # resto da descrição (lazy)
        r'\s+(-?R\$\s*[\d.,]+)',              # valor
        re.IGNORECASE,
    )
    padrao_generico = re.compile(
        r'(\d{2}/\d{2})\s+\d{2}/\d{2}\s+'
        r'(\S.*?)\s{2,}'                       # coluna do tipo (qualquer rótulo)
        r'(\S.*?)'                             # descrição
        r'\s+(-?R\$\s*[\d.,]+)\s*$',           # valor no fim da linha
    )

    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        # Pular cabeçalhos e totais
        if any(k in linha for k in ['Saldo', 'Entradas:', 'Saídas:', 'Data lançamento', 'Extrato']):
            continue

        m = padrao.search(linha)
        generico = None
        if not m:
            # Rótulo de tipo fora da lista acima (ex: "Débito de Cartão" --
            # compra no débito). Sem esse fallback a linha era descartada
            # em silêncio e a conciliação acusava o lançamento certo do
            # sistema como "Faltando no banco" (achado real 05/12/2026:
            # Posto Xodó R$10 em 08/2026 e Auto Posto Jaraguá R$20 em
            # 09/2026). A coluna do tipo é separada da descrição por 2+
            # espaços (pdftotext -layout) e o sentido vem do SINAL do valor.
            generico = padrao_generico.search(linha)
        if m:
            data_str  = m.group(1)
            tipo_txt  = m.group(2).lower()
            desc      = (m.group(2) + ' ' + m.group(3)).strip()
            valor_str = m.group(4)
        elif generico:
            data_str  = generico.group(1)
            desc      = (generico.group(2) + ' ' + generico.group(3)).strip()
            valor_str = generico.group(4)
            tipo_txt  = 'saida' if valor_str.strip().startswith('-') else 'entrada'
        if m or generico:

            try:
                dia, mes = data_str.split('/')
                data = datetime(ano, int(mes), int(dia)).date()
            except (ValueError, OverflowError):
                continue

            val, _ = _parse_valor(valor_str)
            tipo = 'ENTRADA' if 'entrada' in tipo_txt else 'SAIDA'

            resultados.append({
                'data': data,
                'descricao': desc[:500],
                'valor': val,
                'tipo': tipo,
            })

    return resultados


_MESES_PT = {
    'jan': 1, 'fev': 2, 'mar': 3, 'abr': 4, 'mai': 5, 'jun': 6,
    'jul': 7, 'ago': 8, 'set': 9, 'out': 10, 'nov': 11, 'dez': 12,
}


def parse_c6_fatura(texto: str, ano: int | None = None) -> list[dict]:
    """
    Parseia FATURA de cartão de crédito C6 — documento bem diferente do
    extrato de conta corrente (parse_c6): é a fatura mensal (compras,
    IOF, pagamentos), sem as colunas "Entrada/Saída" do extrato.

    Formato de cada linha, na seção "Transações do cartão principal":
        DD mmm   DESCRIÇÃO   [info extra: USD .../Cotação USD: ...]   VALOR
    Sem sinal — tudo é débito na fatura (SAIDA), exceto linhas de
    pagamento/crédito (descrição contém "pagamento" — cobre tanto
    "Inclusao de Pagamento" quanto "Pagamento CDB", os dois rótulos reais
    já vistos), que reduzem o valor devido (ENTRADA).

    Importante: a data de cada transação pode cair em mês ANTERIOR ao mês
    de vencimento da fatura — settlement internacional atrasado é comum
    (ex: compra feita em 23/mai só aparece na fatura com vencimento em
    julho). Por isso esta função NÃO filtra por mês — quem chama decide a
    janela de comparação com o Livro Caixa (ver conciliar_extrato.py).
    """
    if ano is None:
        ano = datetime.now().year

    inicio = texto.find('Transações do cartão principal')
    if inicio == -1:
        return []
    trecho = texto[inicio:]

    padrao = re.compile(r'^\s*(\d{1,2})\s+([a-z]{3})\s+(.+?)\s{2,}([\d.,]+)\s*$')

    resultados = []
    for linha in trecho.splitlines():
        m = padrao.match(linha)
        if not m:
            continue

        dia_str, mes_str, desc, valor_str = m.groups()
        mes_num = _MESES_PT.get(mes_str.lower())
        if not mes_num:
            continue

        try:
            data = datetime(ano, mes_num, int(dia_str)).date()
        except (ValueError, OverflowError):
            continue

        try:
            valor = Decimal(valor_str.replace('.', '').replace(',', '.'))
        except Exception:
            continue

        desc_limpa = re.sub(r'\s+', ' ', desc).strip()
        tipo = 'ENTRADA' if 'pagamento' in desc_limpa.lower() else 'SAIDA'

        resultados.append({
            'data': data,
            'descricao': desc_limpa[:500],
            'valor': valor,
            'tipo': tipo,
        })

    return resultados


def parse_btg(texto: str, ano: int | None = None) -> list[dict]:
    """
    Parseia extrato BTG. Formato mais simples — pode não ter transações frequentes.
    Tenta detectar linhas com data + descrição + valor.

    O extrato tem DUAS colunas numéricas por lançamento: "Entradas / Saídas (R$)"
    (o valor da transação) e "Saldo (R$)" (saldo acumulado após a transação).
    O regex captura o PRIMEIRO número após a descrição (valor da transação) e
    absorve um segundo número opcional no fim da linha (saldo), sem capturá-lo —
    nunca usar o saldo como valor da transação.
    """
    if ano is None:
        ano = datetime.now().year

    # Realocação automática entre "bolsos" do mesmo BTG (Conta Corrente ↔
    # Conta Remunerada) sempre aparece como DUAS linhas no extrato (valor
    # igual, sinal oposto, mesma data) — é rendimento automático varrendo
    # dinheiro pra aplicação e de volta, efeito líquido ZERO na conta, não é
    # uma transação externa de verdade (mesma regra já documentada pro
    # Livro Caixa: "transferência entre bolsos do mesmo banco... não deve
    # contar"). Sem filtrar aqui, essas duas linhas entram na lista ANTES
    # da transação real do mesmo dia/valor e roubam o match dela no
    # conciliar_extrato, sobrando como falso "Faltando sistema" pra
    # transação que na verdade já está lançada certinha (achado real:
    # BTG abr/2026 e jul/2026, R$200 e R$204).
    _DESCRICOES_INTERNAS_BTG = (
        'aplicação conta remunerada',
        'débito na conta corrente',
        'resgate conta remunerada',
        'crédito na conta corrente',
    )

    resultados = []
    padrao = re.compile(
        r'(\d{2}/\d{2}(?:/\d{2,4})?)\s+'
        r'(.+?)\s+'
        r'(-?R?\$?\s*[\d.,]+)'
        r'(?:\s+-?R?\$?\s*[\d.,]+)?\s*$'
    )

    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha or any(k in linha for k in ['Saldo', 'Total', 'Data', 'Extrato']):
            continue
        if any(p in linha.lower() for p in _DESCRICOES_INTERNAS_BTG):
            continue
        m = padrao.search(linha)
        if m:
            data_str  = m.group(1)
            desc      = m.group(2).strip()
            valor_str = m.group(3)

            try:
                partes = data_str.split('/')
                dia, mes = int(partes[0]), int(partes[1])
                data = datetime(ano, mes, dia).date()
            except (ValueError, OverflowError, IndexError):
                continue

            try:
                val, tipo = _parse_valor(valor_str)
            except Exception:
                continue

            resultados.append({
                'data': data,
                'descricao': desc[:500],
                'valor': val,
                'tipo': tipo,
            })

    return resultados


def inferir_categoria_descricao(descricao: str) -> str | None:
    """Tenta inferir uma categoria pelo nome na descrição."""
    desc_lower = descricao.lower()
    mapeamento = [
        (['aluguel', 'locação'], 'Aluguel'),
        (['contador', 'contabil', 'contábil', 'escritório contabil'], 'Contabilidade'),
        (['integrator', 'hostinger', 'aws', 'digitalocean', 'server', 'nuvem', 'cloud', 'infra'], 'Infraestrutura'),
        (['salario', 'salário', 'folha', 'remuner'], 'Pessoal'),
        (['energia', 'eletric', 'luz'], 'Energia'),
        (['telefon', 'internet', 'algar', 'vivo', 'claro', 'tim', 'telecom'], 'Telecomunicações'),
        (['imposto', 'das ', 'irpj', 'csll', 'pis', 'cofins', 'inss', 'fgts'], 'Impostos'),
        (['marketing', 'publicidade', 'anuncio', 'anúncio', 'trafego', 'tráfego'], 'Marketing'),
        (['software', 'licença', 'assinatura', 'subscription', 'github', 'figma', 'notion'], 'Software'),
    ]
    for palavras, categoria in mapeamento:
        if any(p in desc_lower for p in palavras):
            return categoria
    return None

import { useState, useEffect, useRef } from 'react'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import { FinanceiroTable, inputStyle, Spinner, Vazio, formatMoeda, formatData, BotaoPdf, Paginacao, paginar } from '../../../components/sistema/FinanceiroTable'
import { financeiroApi } from '../../../services/financeiroApi'

// Extrato de UMA conta, no formato do extrato do banco: lançamentos do
// Livro Caixa em data decrescente com saldo linha a linha. Pensado pra
// acompanhar a conta e pra comparar com o app do banco na conciliação —
// por isso mostra TODAS as linhas, inclusive estornadas e os estornos
// (o banco mostra as duas pernas). Período fica na URL (?inicio=&fim=)
// pra poder abrir em outra aba / mandar o link.

const ORIGEM_CFG = { APORTE: '#063BF8', RECEITA: '#10b981', DESPESA: '#f59e0b', MANUAL: '#6b7280', TRANSFER: '#a78bca', ESTORNO: '#a78bca' }
const CONC_CFG = {
  CONCILIADO:     { label: '✓ Conciliado',          cor: '#10b981' },
  FALTANDO_BANCO: { label: '⚠ Não achado no banco', cor: '#f59e0b' },
}
const POR_PAGINA = 50

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
function mesDe(offset) {
  const hoje = new Date()
  const ini = new Date(hoje.getFullYear(), hoje.getMonth() + offset, 1)
  const fim = new Date(hoje.getFullYear(), hoje.getMonth() + offset + 1, 0)
  return { inicio: iso(ini), fim: iso(fim) }
}

const badge = (cor) => ({ marginLeft: 8, fontSize: 10, background: cor + '22', color: cor, borderRadius: 4, padding: '1px 5px', whiteSpace: 'nowrap' })
const btnPeriodo = (ativo) => ({
  background: ativo ? 'rgba(6,59,248,0.2)' : 'rgba(255,255,255,0.06)', color: ativo ? '#6b8fff' : '#a78bca',
  border: 'none', borderRadius: 8, padding: '7px 12px', fontSize: 12, fontWeight: 600, cursor: 'pointer',
})

export default function ExtratoContaPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  // Sem parâmetro = tudo (mais recente primeiro, paginado) — como o app do
  // banco abre. Abrir no mês atual mostrava tela vazia em conta parada.
  const inicio = searchParams.get('inicio') ?? ''
  const fim    = searchParams.get('fim') ?? ''
  const tudo   = !inicio && !fim

  const [extrato, setExtrato] = useState(null)
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState('')
  const [pagina, setPagina] = useState(1)
  const requestIdRef = useRef(0)

  useEffect(() => {
    setCarregando(true); setErro('')
    const requestId = ++requestIdRef.current
    const params = { conta: id }
    if (inicio) params.data_inicio = inicio
    if (fim) params.data_fim = fim
    financeiroApi.extratoConta(params)
      .then(r => { if (requestId === requestIdRef.current) { setExtrato(r.data); setPagina(1) } })
      .catch(e => { if (requestId === requestIdRef.current) setErro(e.response?.data?.detail || 'Erro ao carregar extrato.') })
      .finally(() => { if (requestId === requestIdRef.current) setCarregando(false) })
  }, [id, inicio, fim])

  const setPeriodo = (p) => setSearchParams(p, { replace: true })
  const mesAtual = mesDe(0), mesPassado = mesDe(-1)
  const ehPeriodo = (p) => !tudo && inicio === p.inicio && fim === p.fim

  const conta = extrato?.conta
  const ehCartao = conta?.tipo === 'CARTEIRA'
  const lancamentos = extrato?.lancamentos ?? []
  const visiveis = paginar(lancamentos, pagina, POR_PAGINA)

  const colunas = [
    { key: 'data', label: 'Data', render: r => formatData(r.data), muted: true },
    { key: 'descricao', label: 'Histórico', render: r => (
      <span style={{ opacity: r.estornado && !r.estorno_de ? 0.5 : 1 }}>
        {r.descricao}
        {r.estornado && !r.estorno_de && <span style={badge('#a78bca')}>Estornado</span>}
        {r.estorno_de && <span style={badge('#10b981')}>Estorno</span>}
      </span>
    )},
    { key: 'origem', label: 'Origem', render: r => (
      <span style={{ fontSize: 11, background: (ORIGEM_CFG[r.origem] || '#6b7280') + '22', color: ORIGEM_CFG[r.origem] || '#6b7280', borderRadius: 6, padding: '2px 7px' }}>
        {r.origem_label || r.origem}
      </span>
    )},
    { key: 'valor', label: 'Valor', render: r => (
      <span style={{ color: r.tipo === 'ENTRADA' ? '#10b981' : '#f87171', fontWeight: 600 }}>
        {r.tipo === 'SAIDA' ? '- ' : '+ '}{formatMoeda(r.valor)}
      </span>
    )},
    { key: 'saldo_atual', label: 'Saldo', render: r => (
      <span style={{ color: Number(r.saldo_atual) < 0 ? '#f87171' : '#f1f5f9', fontWeight: 600 }}>{formatMoeda(r.saldo_atual)}</span>
    )},
    { key: 'conciliacao_status', label: 'Conciliação', render: r => {
      const cfg = CONC_CFG[r.conciliacao_status]
      return cfg
        ? <span style={{ fontSize: 11, background: cfg.cor + '22', color: cfg.cor, borderRadius: 6, padding: '2px 7px', whiteSpace: 'nowrap' }}>{cfg.label}</span>
        : <span style={{ fontSize: 11, color: '#6b6b8a' }}>—</span>
    }},
  ]

  const resumo = extrato ? [
    { label: 'Saldo de abertura',   valor: extrato.saldo_abertura,   cor: '#a78bca' },
    { label: 'Entradas',            valor: extrato.total_entradas,   cor: '#10b981' },
    { label: 'Saídas',              valor: extrato.total_saidas,     cor: '#f87171' },
    { label: 'Saldo de fechamento', valor: extrato.saldo_fechamento, cor: Number(extrato.saldo_fechamento) < 0 ? '#f87171' : '#063BF8' },
  ] : []

  return (
    <div style={{ padding: '24px 16px' }}>
      <button onClick={() => navigate('/sistema/financeiro/contas')}
        style={{ background: 'none', border: 'none', color: '#a78bca', fontSize: 13, cursor: 'pointer', padding: 0, marginBottom: 12 }}>
        ← Contas Bancárias
      </button>

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: '#f1f5f9' }}>Extrato {conta ? `· ${conta.nome}` : ''}</h1>
          {conta && (
            <div style={{ fontSize: 12, color: '#6b6b8a', marginTop: 4 }}>
              {conta.tipo_label}{conta.banco ? ` · ${conta.banco}` : ''}{conta.agencia ? ` · Ag ${conta.agencia}` : ''}{conta.numero ? ` · Cc ${conta.numero}` : ''}
            </div>
          )}
        </div>
        <BotaoPdf onGerar={() => financeiroApi.livroCaixaPdf({
          conta: id, data_inicio: inicio || undefined, data_fim: fim || undefined,
        })} />
      </div>

      {/* Período */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 20 }}>
        <button style={btnPeriodo(ehPeriodo(mesAtual))}   onClick={() => setPeriodo(mesAtual)}>Este mês</button>
        <button style={btnPeriodo(ehPeriodo(mesPassado))} onClick={() => setPeriodo(mesPassado)}>Mês passado</button>
        <button style={btnPeriodo(tudo)}                  onClick={() => setPeriodo({})}>Tudo</button>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input type="date" style={{ ...inputStyle, width: 150 }} value={inicio}
            onChange={e => setPeriodo({ inicio: e.target.value, fim: fim || e.target.value })} />
          <span style={{ color: '#6b6b8a', fontSize: 12 }}>até</span>
          <input type="date" style={{ ...inputStyle, width: 150 }} value={fim}
            onChange={e => setPeriodo({ inicio: inicio || e.target.value, fim: e.target.value })} />
        </div>
      </div>

      {erro && <div style={{ color: '#f87171', fontSize: 14, marginBottom: 16 }}>{erro}</div>}

      {extrato && !extrato.cadeia_integra && (
        <div style={{ background: 'rgba(239,68,68,0.1)', border: '1px solid rgba(239,68,68,0.3)', color: '#f87171', borderRadius: 10, padding: '10px 14px', fontSize: 13, marginBottom: 16 }}>
          ⚠️ Saldo da cadeia ({formatMoeda(extrato.saldo_cadeia)}) diferente do saldo somado ({formatMoeda(extrato.saldo_soma)}).
          A coluna "Saldo" pode estar errada — rodar <code>reconstruir_saldo_livro_caixa</code>.
        </div>
      )}

      {ehCartao && (
        <div style={{ background: 'rgba(245,158,11,0.08)', color: '#f59e0b', borderRadius: 10, padding: '8px 14px', fontSize: 12, marginBottom: 16 }}>
          💳 Conta de cartão: saldo negativo é fatura em aberto (dívida), não falta de dinheiro.
        </div>
      )}

      {extrato && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginBottom: 20 }}>
          {resumo.map(({ label, valor, cor }) => (
            <div key={label} style={{ background: '#1a0a2e', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, padding: 14 }}>
              <p style={{ fontSize: 11, color: '#a78bca', marginBottom: 6 }}>{label}</p>
              <p style={{ fontSize: 18, fontWeight: 700, color: cor }}>{formatMoeda(valor ?? 0)}</p>
            </div>
          ))}
        </div>
      )}

      {carregando ? <Spinner /> : lancamentos.length === 0
        ? <Vazio msg="Nenhum lançamento nesse período." />
        : (
          <>
            <FinanceiroTable colunas={colunas} dados={visiveis} />
            <Paginacao pagina={pagina} total={lancamentos.length} porPagina={POR_PAGINA} onChange={setPagina} />
          </>
        )}
    </div>
  )
}

import { useState, useEffect, useCallback, useRef } from 'react'
import { inputStyle, Spinner, Vazio, ModalBase, BotoesModal, formatMoeda, formatData, BotaoPdf } from '../../../components/sistema/FinanceiroTable'
import { MesesColapsaveis, agruparPorMes } from '../../../components/sistema/MesesColapsaveis'
import { financeiroApi } from '../../../services/financeiroApi'
import { useAuth } from '../../../contexts/AuthContext'

const TIPO_COR   = { ENTRADA: '#10b981', SAIDA: '#FF0000' }
const ORIGEM_CFG = { APORTE: '#063BF8', RECEITA: '#10b981', DESPESA: '#f59e0b', MANUAL: '#6b7280', TRANSFER: '#a78bca', ESTORNO: '#a78bca' }

export default function LivroCaixaPage() {
  const { usuario } = useAuth()
  const isAdmin = usuario?.perfil === 'ADMIN'

  const [lancamentos, setLancamentos] = useState([])
  const [totais, setTotais] = useState(null)
  const [contas, setContas] = useState([])
  const [carregando, setCarregando] = useState(true)
  const [filtros, setFiltros] = useState({ conta: '', tipo: '', origem: '' })
  const [modalEstorno, setModalEstorno] = useState(null)
  const [motivo, setMotivo] = useState('')
  const [salvando, setSalvando] = useState(false)
  const requestIdRef = useRef(0)

  const carregar = useCallback(() => {
    setCarregando(true)
    const requestId = ++requestIdRef.current
    const params = {}
    if (filtros.conta)   params.conta   = filtros.conta
    if (filtros.tipo)    params.tipo    = filtros.tipo
    if (filtros.origem)  params.origem  = filtros.origem
    Promise.all([
      financeiroApi.listarLivroCaixa(params),
      financeiroApi.totaisLivroCaixa(params),
    ]).then(([r, t]) => {
      // Ignora resposta de um pedido antigo que chegou depois de um mais
      // novo (ex: troca rapida de filtro) — senao o resultado desatualizado
      // sobrescreve o filtro atual selecionado na tela.
      if (requestId !== requestIdRef.current) return
      setLancamentos(r.data.results ?? r.data)
      setTotais(t.data)
    }).catch(() => {}).finally(() => {
      if (requestId === requestIdRef.current) setCarregando(false)
    })
  }, [filtros])

  useEffect(() => { carregar() }, [carregar])
  useEffect(() => {
    financeiroApi.listarContas().then(r => setContas(r.data.results ?? r.data)).catch(() => {})
  }, [])

  const handleEstornar = async (e) => {
    e.preventDefault()
    if (!motivo.trim()) return
    setSalvando(true)
    try {
      await financeiroApi.estornar(modalEstorno.id, { motivo })
      setModalEstorno(null); setMotivo(''); carregar()
    } catch { } finally { setSalvando(false) }
  }

  // Mês mais recente primeiro; estornado aparece apagado e fica fora dos totais do mês (igual ao Fluxo de Caixa).
  const meses = agruparPorMes(lancamentos, 'data', 'desc')
  const somaTipo = (itens, tipo) => itens.reduce((acc, l) => acc + (!l.estornado && l.tipo === tipo ? parseFloat(l.valor) : 0), 0)
  const badge = (texto, cor) => (
    <span style={{ fontSize: 10, background: cor + '22', color: cor, borderRadius: 6, padding: '1px 6px' }}>{texto}</span>
  )

  const linha = (r) => (
    <div key={r.id} style={{ padding: '10px 20px', borderTop: '1px solid rgba(255,255,255,0.05)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
      <div style={{ minWidth: 0, flex: 1, opacity: r.estornado ? 0.45 : 1 }}>
        <div style={{ color: '#f1f5f9', fontSize: 13, fontWeight: 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={r.descricao}>
          {r.descricao}
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 4, alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ color: '#6b6b8a', fontSize: 11 }}>{formatData(r.data)}</span>
          {badge(r.origem, ORIGEM_CFG[r.origem] || '#6b7280')}
          {r.conta_nome && <span style={{ color: '#a78bca', fontSize: 11 }}>{r.conta_nome}</span>}
          {r.estornado && badge('Estornado', '#a78bca')}
          {r.origem === 'ESTORNO' && badge('Estorno', '#10b981')}
        </div>
      </div>
      <div style={{ textAlign: 'right', flexShrink: 0 }}>
        <div style={{ color: TIPO_COR[r.tipo], fontWeight: 700, fontSize: 14, opacity: r.estornado ? 0.45 : 1 }}>
          {r.tipo === 'SAIDA' ? '- ' : '+ '}{formatMoeda(r.valor)}
        </div>
        <div style={{ color: '#6b6b8a', fontSize: 11, marginTop: 2, opacity: r.estornado ? 0.45 : 1 }}>saldo {formatMoeda(r.saldo_atual)}</div>
        {isAdmin && !r.estornado && (
          <button
            style={{ marginTop: 6, background: 'rgba(248,113,113,0.15)', color: '#f87171', border: 'none', borderRadius: 8, padding: '4px 10px', fontSize: 12, cursor: 'pointer' }}
            onClick={() => { setModalEstorno(r); setMotivo('') }}>
            ↩️ Estornar
          </button>
        )}
      </div>
    </div>
  )

  return (
    <>
      <div style={{ padding: '24px 24px 0' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: '#f1f5f9' }}>Livro Caixa</h1>
          <BotaoPdf onGerar={() => financeiroApi.livroCaixaPdf({
            conta: filtros.conta || undefined, tipo: filtros.tipo || undefined, origem: filtros.origem || undefined,
          })} />
        </div>

        {totais && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 16, marginBottom: 24 }}>
            {[
              { label: 'Total Entradas', valor: totais.total_entradas, cor: '#10b981' },
              { label: 'Total Saídas',   valor: totais.total_saidas,   cor: '#FF0000' },
              { label: 'Saldo Atual',    valor: totais.saldo_atual,    cor: '#063BF8' },
            ].map(({ label, valor, cor }) => (
              <div key={label} style={{ background: '#1a0a2e', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, padding: 16 }}>
                <p style={{ fontSize: 12, color: '#a78bca', marginBottom: 6 }}>{label}</p>
                <p style={{ fontSize: 20, fontWeight: 700, color: cor }}>{formatMoeda(valor ?? 0)}</p>
              </div>
            ))}
          </div>
        )}

        <div style={{ display: 'flex', gap: 12, marginBottom: 20, flexWrap: 'wrap' }}>
          <select style={{ ...inputStyle, width: 180 }} value={filtros.conta} onChange={e => setFiltros(f => ({ ...f, conta: e.target.value }))}>
            <option value="">Todas as contas</option>
            {contas.map(c => <option key={c.id} value={c.id}>{c.nome}</option>)}
          </select>
          <select style={{ ...inputStyle, width: 150 }} value={filtros.tipo} onChange={e => setFiltros(f => ({ ...f, tipo: e.target.value }))}>
            <option value="">Entrada e Saída</option>
            <option value="ENTRADA">Entrada</option>
            <option value="SAIDA">Saída</option>
          </select>
          <select style={{ ...inputStyle, width: 150 }} value={filtros.origem} onChange={e => setFiltros(f => ({ ...f, origem: e.target.value }))}>
            <option value="">Todas origens</option>
            <option value="APORTE">Aporte</option>
            <option value="RECEITA">Receita</option>
            <option value="DESPESA">Despesa</option>
            <option value="MANUAL">Manual</option>
            <option value="TRANSFER">Transferencia</option>
            <option value="ESTORNO">Estorno</option>
          </select>
        </div>

        {carregando ? <Spinner /> : meses.length === 0 ? <Vazio /> : (
          <MesesColapsaveis
            meses={meses}
            resumo={itens => (
              <>
                <span style={{ color: '#10b981' }}>+ {formatMoeda(somaTipo(itens, 'ENTRADA'))}</span>
                <span style={{ color: '#f87171' }}>- {formatMoeda(somaTipo(itens, 'SAIDA'))}</span>
              </>
            )}>
            {itens => itens.map(linha)}
          </MesesColapsaveis>
        )}
      </div>

      {modalEstorno && (
        <ModalBase titulo="Estornar Lançamento" onClose={() => setModalEstorno(null)} maxW="max-w-md">
          <form onSubmit={handleEstornar} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <p style={{ fontSize: 14, color: '#a78bca' }}>{modalEstorno.descricao} — {formatMoeda(modalEstorno.valor)}</p>
            <div>
              <label style={{ fontSize: 12, color: '#a78bca', display: 'block', marginBottom: 4 }}>Motivo do estorno *</label>
              <textarea style={{ ...inputStyle, minHeight: 70 }} value={motivo} onChange={e => setMotivo(e.target.value)} placeholder="Ex: Lançamento duplicado" />
            </div>
            <BotoesModal onCancel={() => setModalEstorno(null)} salvando={salvando} labelConfirmar="Confirmar Estorno" />
          </form>
        </ModalBase>
      )}
    </>
  )
}

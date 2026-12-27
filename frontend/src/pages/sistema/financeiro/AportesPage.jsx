import { useState, useEffect, useCallback } from 'react'
import { useAuth } from '../../../contexts/AuthContext'
import { BadgeStatus, inputStyle, Spinner, Vazio, ModalBase, BotoesModal, formatMoeda, formatData, BotaoPdf } from '../../../components/sistema/FinanceiroTable'
import { financeiroApi } from '../../../services/financeiroApi'

const MESES_PT = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']
function nomeMes(chave) {
  const [ano, mes] = chave.split('-')
  return MESES_PT[parseInt(mes) - 1] + ' ' + ano
}

const TIPO_CFG = {
  CAPITAL_SOCIAL: { label: 'Capital Social', cor: '#063BF8' },
  SOCIO:          { label: 'Aporte do Fundador', cor: '#3d0361' },
  INVESTIDOR:     { label: 'Investidor',       cor: '#10b981' },
  EMPRESTIMO:     { label: 'Empréstimo',       cor: '#f59e0b' },
}

// Data local (toISOString é UTC: depois das 21h em Brasília já viraria o dia seguinte).
const hoje = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
const formVazio = { tipo: 'CAPITAL_SOCIAL', descricao: '', valor: '', conta: '', data: '', responsavel: '', observacoes: '' }
const btnAcao = (cor) => ({ background: `${cor}22`, color: cor, border: 'none', borderRadius: 8, padding: '5px 10px', fontSize: 12, cursor: 'pointer' })
const labelStyle = { fontSize: 12, color: '#a78bca', display: 'block', marginBottom: 4 }

// A API pagina de 20 em 20; a tela mostra o histórico inteiro e o total, então busca todas as páginas.
async function listarTodosAportes() {
  const todos = []
  for (let page = 1; page <= 50; page++) {
    const { data } = await financeiroApi.listarAportes({ page })
    if (!data.results) return data
    todos.push(...data.results)
    if (!data.next) break
  }
  return todos
}

export default function AportesPage() {
  const { usuario } = useAuth()
  // Escrita de aporte é exclusiva do ADMIN no backend (AporteViewSet); os demais perfis só leem.
  const isAdmin = usuario?.perfil === 'ADMIN'
  const [dados, setDados] = useState([])
  const [contas, setContas] = useState([])
  const [carregando, setCarregando] = useState(true)
  const [filtroTipo, setFiltroTipo] = useState('')
  const [busca, setBusca] = useState('')
  const [modal, setModal] = useState(false)
  const [editando, setEditando] = useState(null)
  const [form, setForm] = useState(formVazio)
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState('')

  const carregar = useCallback(() => {
    setCarregando(true)
    Promise.all([listarTodosAportes(), financeiroApi.listarContas()])
      .then(([a, c]) => {
        setDados(a)
        setContas(c.data.results ?? c.data)
      }).catch(() => {}).finally(() => setCarregando(false))
  }, [])

  useEffect(() => { carregar() }, [carregar])

  const abrirNovo = () => { setEditando(null); setForm({ ...formVazio, data: hoje(), responsavel: usuario?.nome || '' }); setErro(''); setModal(true) }
  const abrirEdicao = (a) => {
    setEditando(a)
    setForm({ tipo: a.tipo, descricao: a.descricao, valor: a.valor, conta: a.conta, data: a.data, responsavel: a.responsavel, observacoes: a.observacoes || '' })
    setErro(''); setModal(true)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!form.descricao || !form.valor || !form.conta || !form.data) { setErro('Preencha os campos obrigatórios.'); return }
    setSalvando(true); setErro('')
    try {
      if (editando) await financeiroApi.editarAporte(editando.id, form)
      else await financeiroApi.criarAporte(form)
      setModal(false); carregar()
    } catch (e) {
      setErro(e.response?.data ? Object.values(e.response.data).flat().join(' ') : 'Erro ao salvar.')
    } finally { setSalvando(false) }
  }

  const termo = busca.trim().toLowerCase()
  const filtrados = dados.filter(a =>
    (!filtroTipo || a.tipo === filtroTipo) &&
    (!termo || [a.descricao, a.responsavel, a.conta_nome].some(v => (v || '').toLowerCase().includes(termo)))
  )

  // Agrupa por mês da data do aporte, mais recente primeiro (é histórico, não agenda).
  const porMes = {}
  filtrados.forEach(item => {
    const chave = item.data.slice(0, 7)
    if (!porMes[chave]) porMes[chave] = []
    porMes[chave].push(item)
  })
  const mesesOrdenados = Object.keys(porMes).sort((a, b) => b.localeCompare(a))
  const soma = (itens) => itens.reduce((acc, i) => acc + parseFloat(i.valor || 0), 0)
  const totalGeral = soma(filtrados)

  return (
    <>
      <div style={{ padding: '24px 24px 0' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, gap: 12, flexWrap: 'wrap' }}>
          <div>
            <h1 style={{ fontSize: 22, fontWeight: 700, color: '#f1f5f9' }}>Aportes</h1>
            {!carregando && filtrados.length > 0 && (
              <div data-testid="aportes-total" style={{ fontSize: 13, color: '#a78bca', marginTop: 2 }}>
                Total: <span style={{ color: '#10b981', fontWeight: 700 }}>{formatMoeda(totalGeral)}</span> · {filtrados.length} {filtrados.length === 1 ? 'aporte' : 'aportes'}
              </div>
            )}
          </div>
          <div style={{ display: 'flex', gap: 10 }}>
            <BotaoPdf onGerar={() => financeiroApi.aportesPdf()} />
            {isAdmin && (
              <button onClick={abrirNovo} style={{ backgroundColor: '#063BF8', color: '#fff', border: 'none', borderRadius: 10, padding: '9px 18px', fontSize: 14, fontWeight: 600, cursor: 'pointer' }}>
                Novo Aporte
              </button>
            )}
          </div>
        </div>

        <div style={{ display: 'flex', gap: 12, marginBottom: 20, flexWrap: 'wrap' }}>
          <select style={{ ...inputStyle, width: 180 }} value={filtroTipo} onChange={e => setFiltroTipo(e.target.value)}>
            <option value="">Todos tipos</option>
            {Object.entries(TIPO_CFG).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
          <input type="text" placeholder="Descrição, responsável ou conta..." style={{ ...inputStyle, width: 240, maxWidth: '100%' }} value={busca} onChange={e => setBusca(e.target.value)} />
          {(filtroTipo || busca) && (
            <button
              onClick={() => { setFiltroTipo(''); setBusca('') }}
              style={{ background: 'transparent', border: '1px solid rgba(167,139,202,0.3)', color: '#a78bca', borderRadius: 8, padding: '6px 12px', fontSize: 12, cursor: 'pointer' }}>
              Limpar filtros
            </button>
          )}
        </div>

        {carregando ? <Spinner /> : mesesOrdenados.length === 0 ? <Vazio msg={(filtroTipo || busca) ? 'Nenhum aporte encontrado para esse filtro.' : undefined} /> : (
          <div style={{ paddingBottom: 32 }}>
            {mesesOrdenados.map(chave => {
              const itens = porMes[chave]
              return (
                <div key={chave} data-testid="aporte-mes" style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, marginBottom: 16, overflow: 'hidden' }}>
                  <div style={{ background: 'rgba(255,255,255,0.05)', padding: '12px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontWeight: 700, color: '#f1f5f9', fontSize: 15 }}>{nomeMes(chave)}</span>
                    <span style={{ fontWeight: 700, color: '#10b981', fontSize: 15 }}>{formatMoeda(soma(itens))}</span>
                  </div>
                  <div>
                    {itens.map(item => (
                      <div key={item.id} style={{ padding: '12px 20px', borderTop: '1px solid rgba(255,255,255,0.05)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div style={{ color: '#f1f5f9', fontSize: 13, fontWeight: 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={item.observacoes || item.descricao}>
                            {item.descricao}
                          </div>
                          <div style={{ display: 'flex', gap: 8, marginTop: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                            {item.responsavel && <span style={{ color: '#a78bca', fontSize: 11 }}>{item.responsavel}</span>}
                            <BadgeStatus status={item.tipo} config={TIPO_CFG} />
                            {item.conta_nome && <span style={{ color: '#6b6b8a', fontSize: 11 }}>{item.conta_nome}</span>}
                          </div>
                        </div>
                        <div style={{ textAlign: 'right', flexShrink: 0 }}>
                          <div style={{ color: '#10b981', fontWeight: 700, fontSize: 14 }}>{formatMoeda(item.valor)}</div>
                          <div style={{ color: '#6b6b8a', fontSize: 11, marginTop: 2 }}>{formatData(item.data)}</div>
                          {isAdmin && (
                            <div style={{ display: 'flex', gap: 6, marginTop: 6, justifyContent: 'flex-end' }}>
                              <button style={btnAcao('#6b8fff')} onClick={() => abrirEdicao(item)} title="Editar">✏️</button>
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {modal && (
        <ModalBase titulo={editando ? 'Editar Aporte' : 'Novo Aporte'} onClose={() => setModal(false)}>
          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div>
              <label style={labelStyle}>Tipo *</label>
              <select style={inputStyle} value={form.tipo} onChange={e => setForm(f => ({ ...f, tipo: e.target.value }))}>
                {Object.entries(TIPO_CFG).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
              </select>
            </div>
            <div>
              <label style={labelStyle}>Descrição *</label>
              <input style={inputStyle} value={form.descricao} onChange={e => setForm(f => ({ ...f, descricao: e.target.value }))} placeholder="Ex: Capital social inicial" />
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={labelStyle}>Valor (R$) *</label>
                <input style={inputStyle} type="number" step="0.01" value={form.valor} onChange={e => setForm(f => ({ ...f, valor: e.target.value }))} />
              </div>
              <div>
                <label style={labelStyle}>Data *</label>
                <input style={inputStyle} type="date" value={form.data} onChange={e => setForm(f => ({ ...f, data: e.target.value }))} />
              </div>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={labelStyle}>Conta *</label>
                <select style={inputStyle} value={form.conta} onChange={e => setForm(f => ({ ...f, conta: e.target.value }))}>
                  <option value="">Selecione</option>
                  {contas.map(c => <option key={c.id} value={c.id}>{c.nome}</option>)}
                </select>
              </div>
              <div>
                <label style={labelStyle}>Responsável</label>
                <input style={inputStyle} value={form.responsavel} onChange={e => setForm(f => ({ ...f, responsavel: e.target.value }))} />
              </div>
            </div>
            <div>
              <label style={labelStyle}>Observações</label>
              <textarea style={{ ...inputStyle, minHeight: 64, resize: 'vertical' }} value={form.observacoes} onChange={e => setForm(f => ({ ...f, observacoes: e.target.value }))} />
            </div>
            {erro && <p style={{ color: '#f87171', fontSize: 13 }}>{erro}</p>}
            <BotoesModal onCancel={() => setModal(false)} salvando={salvando} />
          </form>
        </ModalBase>
      )}
    </>
  )
}

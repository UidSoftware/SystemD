import { useEffect, useMemo, useState } from 'react'
import { inputStyle, Spinner, Vazio, formatMoeda, ModalBase, BotoesModal, ModalConfirmar, BadgeStatus } from '../../../components/sistema/FinanceiroTable'
import { financeiroApi } from '../../../services/financeiroApi'
import { useAuth } from '../../../contexts/AuthContext'

// Planejado x Realizado — o planejado é o plano orçamentário do ano (por
// categoria/subcategoria e mês); o realizado vem do backend por COMPETÊNCIA
// (referencia_mes), com os mesmos filtros do DRE, então os totais batem com
// a aba DRE. Plano aprovado é imutável: para revisar, cria-se nova versão.

const MESES = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
const STATUS_CFG = {
  RASCUNHO:  { label: 'Rascunho',  cor: '#f59e0b' },
  APROVADO:  { label: 'Aprovado',  cor: '#10b981' },
  ARQUIVADO: { label: 'Arquivado', cor: '#a78bca' },
}
const VERDE = '#10b981'
const VERMELHO = '#FF0000'
const MUTED = '#a78bca'

const chave = (cat, sub) => `${cat}|${sub ?? ''}`
const num = (v) => {
  const n = Number(String(v ?? '').replace(',', '.'))
  return Number.isFinite(n) ? n : 0
}
const soma = (arr) => arr.reduce((a, b) => a + num(b), 0)

// Valor anual → 12 meses em centavos exatos; a sobra dos centavos vai pra dezembro.
const distribuirAnual = (valor) => {
  const centavos = Math.round(num(valor) * 100)
  const base = Math.floor(centavos / 12)
  return Array.from({ length: 12 }, (_, i) => ((i === 11 ? centavos - base * 11 : base) / 100).toFixed(2))
}

const erroMsg = (e, padrao = 'Não foi possível concluir.') =>
  e?.response?.data?.detail || padrao

const btn = (cor = '#063BF8', ativo = true) => ({
  background: ativo ? cor : 'rgba(255,255,255,0.06)', color: ativo ? '#fff' : MUTED,
  border: 'none', borderRadius: 8, padding: '8px 14px', fontSize: 13, fontWeight: 600, cursor: 'pointer', whiteSpace: 'nowrap',
})
const btnSec = { ...btn(), background: 'rgba(255,255,255,0.06)', color: MUTED }

export default function PlanejamentoPage() {
  const { usuario } = useAuth()
  const podeEscrever = ['ADMIN', 'FINANCEIRO'].includes(usuario?.perfil)
  const hoje = new Date()

  const [ano, setAno] = useState(hoje.getFullYear())
  const [planos, setPlanos] = useState([])
  const [planoId, setPlanoId] = useState(null)
  const [modo, setModo] = useState('comparativo')
  const [mes, setMes] = useState(hoje.getMonth() + 1)
  const [limite, setLimite] = useState(10)
  const [grade, setGrade] = useState(null)
  const [valores, setValores] = useState({})
  const [sujo, setSujo] = useState(false)
  const [comp, setComp] = useState(null)
  const [carregando, setCarregando] = useState(false)
  const [salvando, setSalvando] = useState(false)
  const [aviso, setAviso] = useState(null)
  const [confirmar, setConfirmar] = useState(null)
  const [modalReajuste, setModalReajuste] = useState(false)

  const plano = planos.find(p => p.id === planoId) || null
  const editavel = podeEscrever && plano?.editavel

  // ── carregamento ─────────────────────────────────────────────────────
  const carregarPlanos = (anoAlvo = ano, preferir = null) => {
    setCarregando(true)
    return financeiroApi.listarPlanos({ ano: anoAlvo })
      .then(r => {
        const lista = r.data.results || []
        setPlanos(lista)
        const escolhido = lista.find(p => p.id === preferir)
          || lista.find(p => p.status === 'APROVADO')
          || lista.find(p => p.status === 'RASCUNHO')
          || lista[0]
        setPlanoId(escolhido?.id ?? null)
        if (!escolhido) { setGrade(null); setComp(null) }
      })
      .catch(e => setAviso({ tipo: 'erro', msg: erroMsg(e, 'Erro ao carregar os planos.') }))
      .finally(() => setCarregando(false))
  }

  const aplicarGrade = (dados) => {
    setGrade(dados)
    const v = {}
    dados.grupos.forEach(g => g.linhas.forEach(l => {
      v[chave(g.categoria_id, l.subcategoria_id)] = l.valores.map(x => Number(x).toFixed(2))
    }))
    setValores(v)
    setSujo(false)
  }

  const carregarDados = () => {
    if (!planoId) return
    setCarregando(true)
    const req = modo === 'planejar'
      ? financeiroApi.gradePlano(planoId).then(r => aplicarGrade(r.data))
      : financeiroApi.comparativoPlano(planoId, { mes, limite }).then(r => setComp(r.data))
    req.catch(e => setAviso({ tipo: 'erro', msg: erroMsg(e, 'Erro ao carregar os dados.') }))
      .finally(() => setCarregando(false))
  }

  useEffect(() => { carregarPlanos(ano) }, [ano])
  useEffect(() => { carregarDados() }, [planoId, modo, mes])

  // Troca de contexto com alteração não salva pede confirmação.
  const guardar = (acao) => {
    if (!sujo) return acao()
    setConfirmar({ msg: 'Há valores não salvos na grade. Descartar as alterações?', labelConfirmar: 'Descartar', onConfirm: () => { setSujo(false); acao() } })
  }

  const executar = async (fn, sucesso) => {
    setSalvando(true)
    setAviso(null)
    try {
      await fn()
      if (sucesso) setAviso({ tipo: 'ok', msg: sucesso })
    } catch (e) {
      setAviso({ tipo: 'erro', msg: erroMsg(e) })
    } finally {
      setSalvando(false)
    }
  }

  // ── ações ────────────────────────────────────────────────────────────
  const criarPlano = () => executar(async () => {
    const r = await financeiroApi.criarPlano({ ano: Number(ano) })
    await carregarPlanos(ano, r.data.id)
    setModo('planejar')
  }, `Plano de ${ano} criado em rascunho.`)

  const salvarGrade = () => executar(async () => {
    const itens = []
    Object.entries(valores).forEach(([k, arr]) => {
      const [cat, sub] = k.split('|')
      arr.forEach((v, i) => itens.push({ categoria: Number(cat), subcategoria: sub ? Number(sub) : null, mes: i + 1, valor: num(v).toFixed(2) }))
    })
    const r = await financeiroApi.salvarGradePlano(planoId, itens)
    aplicarGrade(r.data)
  }, 'Grade salva.')

  const aprovar = () => setConfirmar({
    msg: `Aprovar a versão ${plano.versao} do plano ${plano.ano}? Depois de aprovado o plano não pode ser alterado; uma versão aprovada anterior do mesmo ano vai para Arquivado.`,
    labelConfirmar: 'Aprovar',
    onConfirm: () => executar(async () => { await financeiroApi.aprovarPlano(planoId); await carregarPlanos(ano, planoId) }, 'Plano aprovado.'),
  })

  const novaVersao = () => guardar(() => executar(async () => {
    const r = await financeiroApi.novaVersaoPlano(planoId)
    await carregarPlanos(ano, r.data.id)
    setModo('planejar')
  }, 'Nova versão criada em rascunho, com os valores da versão atual.'))

  const excluir = () => setConfirmar({
    msg: `Excluir o rascunho v${plano.versao} do plano ${plano.ano}?`,
    labelConfirmar: 'Excluir',
    onConfirm: () => executar(async () => { await financeiroApi.excluirPlano(planoId); await carregarPlanos(ano) }, 'Rascunho excluído.'),
  })

  const copiarRealizado = () => setConfirmar({
    msg: `Substituir toda a grade pelo realizado de ${plano.ano - 1} (competência, mês a mês)? Os valores atuais da grade serão sobrescritos.`,
    labelConfirmar: 'Substituir',
    onConfirm: () => executar(async () => {
      const r = await financeiroApi.copiarRealizadoPlano(planoId, { ano_base: plano.ano - 1 })
      aplicarGrade(r.data)
    }, `Grade preenchida com o realizado de ${plano.ano - 1}.`),
  })

  const reajustar = (percentual, lado) => executar(async () => {
    const r = await financeiroApi.reajustarPlano(planoId, { percentual, lado: lado || null })
    aplicarGrade(r.data)
    setModalReajuste(false)
  }, `Reajuste de ${percentual}% aplicado.`)

  const editar = (k, i, v) => {
    setValores(prev => ({ ...prev, [k]: prev[k].map((x, j) => (j === i ? v : x)) }))
    setSujo(true)
  }
  const editarAnual = (k, v) => {
    setValores(prev => ({ ...prev, [k]: distribuirAnual(v) }))
    setSujo(true)
  }

  // ── render ───────────────────────────────────────────────────────────
  return (
    <div style={{ padding: '24px 24px 32px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: '#f1f5f9', margin: 0 }}>Planejado x Realizado</h1>
          <p style={{ fontSize: 12, color: MUTED, margin: '4px 0 0' }}>Realizado por competência, igual ao DRE: receitas recebidas e despesas pagas do mês de referência.</p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <input type="number" min="2020" max="2099" value={ano} aria-label="Ano"
            onChange={e => { const v = e.target.value; guardar(() => setAno(Number(v))) }}
            style={{ ...inputStyle, width: 90 }} />
          {planos.length > 0 && (
            <select value={planoId ?? ''} aria-label="Versão do plano"
              onChange={e => { const v = Number(e.target.value); guardar(() => setPlanoId(v)) }}
              style={{ ...inputStyle, width: 'auto', minWidth: 170 }}>
              {planos.map(p => <option key={p.id} value={p.id}>v{p.versao} · {STATUS_CFG[p.status]?.label}</option>)}
            </select>
          )}
        </div>
      </div>

      {aviso && (
        <div role="status" style={{
          marginBottom: 14, padding: '10px 14px', borderRadius: 10, fontSize: 13,
          background: aviso.tipo === 'erro' ? 'rgba(255,0,0,0.1)' : 'rgba(16,185,129,0.1)',
          color: aviso.tipo === 'erro' ? '#f87171' : VERDE, display: 'flex', justifyContent: 'space-between', gap: 12,
        }}>
          <span>{aviso.msg}</span>
          <button onClick={() => setAviso(null)} style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer' }} aria-label="Fechar aviso">✕</button>
        </div>
      )}

      {carregando && !plano ? <Spinner /> : !plano ? (
        <div style={{ background: '#1a0a2e', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, padding: 24, textAlign: 'center' }}>
          <p style={{ color: '#f1f5f9', fontWeight: 600, margin: '0 0 6px' }}>Nenhum plano orçamentário para {ano}.</p>
          <p style={{ color: MUTED, fontSize: 13, margin: '0 0 16px' }}>
            {podeEscrever ? 'Crie o plano e preencha a grade mês a mês, ou use o realizado do ano anterior como base.' : 'O financeiro ainda não cadastrou o plano deste ano.'}
          </p>
          {podeEscrever && <button onClick={criarPlano} disabled={salvando} style={btn()}>➕ Criar plano de {ano}</button>}
        </div>
      ) : (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 16 }}>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
              <BadgeStatus status={plano.status} config={STATUS_CFG} />
              {plano.status === 'APROVADO' && plano.aprovado_por_nome && (
                <span style={{ fontSize: 12, color: MUTED }}>por {plano.aprovado_por_nome} em {new Date(plano.aprovado_em).toLocaleDateString('pt-BR')}</span>
              )}
              <div style={{ display: 'flex', background: 'rgba(255,255,255,0.04)', borderRadius: 10, padding: 3, marginLeft: 6 }}>
                {[['comparativo', '📊 Comparativo'], ['planejar', '✏️ Planejar']].map(([m, label]) => (
                  <button key={m} onClick={() => guardar(() => setModo(m))}
                    style={{ ...btn(), padding: '6px 12px', background: modo === m ? '#063BF8' : 'transparent', color: modo === m ? '#fff' : MUTED }}>
                    {label}
                  </button>
                ))}
              </div>
            </div>
            {podeEscrever && (
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                {plano.editavel ? (
                  <>
                    {modo === 'planejar' && <StatusSalvo salvando={salvando} sujo={sujo} />}
                    {modo === 'planejar' && <button onClick={salvarGrade} disabled={salvando || !sujo} style={{ ...btn(), opacity: salvando || !sujo ? 0.5 : 1 }}>💾 Salvar grade</button>}
                    <button onClick={() => guardar(aprovar)} disabled={salvando} style={btn(VERDE)}>✅ Aprovar</button>
                    <button onClick={excluir} disabled={salvando} style={btnSec}>🗑️ Excluir rascunho</button>
                  </>
                ) : (
                  <button onClick={novaVersao} disabled={salvando} style={btnSec}>📝 Revisar (nova versão)</button>
                )}
              </div>
            )}
          </div>

          {modo === 'planejar'
            ? <Grade {...{ grade, valores, editavel, carregando, editar, editarAnual, plano, copiarRealizado, abrirReajuste: () => setModalReajuste(true), salvando, sujo }} />
            : <Comparativo {...{ comp, carregando, mes, setMes, limite, setLimite, recarregar: carregarDados }} />}
        </>
      )}

      {modalReajuste && <ModalReajuste onClose={() => setModalReajuste(false)} onAplicar={reajustar} salvando={salvando} sujo={sujo} />}
      <ModalConfirmar config={confirmar} onClose={() => setConfirmar(null)} />
    </div>
  )
}

// ── Grade do planejado ───────────────────────────────────────────────────
function StatusSalvo({ salvando, sujo }) {
  const [txt, cor] = salvando ? ['Salvando…', MUTED] : sujo ? ['● Alterações não salvas', STATUS_CFG.RASCUNHO.cor] : ['✓ Tudo salvo', VERDE]
  return <span data-testid="status-salvo" role="status" style={{ fontSize: 12, fontWeight: 600, color: cor, whiteSpace: 'nowrap' }}>{txt}</span>
}

function Grade({ grade, valores, editavel, carregando, editar, editarAnual, plano, copiarRealizado, abrirReajuste, salvando, sujo }) {
  const [mesMobile, setMesMobile] = useState(new Date().getMonth())
  const totais = useMemo(() => {
    const t = { ENTRADA: Array(12).fill(0), SAIDA: Array(12).fill(0) }
    if (!grade) return t
    grade.grupos.forEach(g => g.linhas.forEach(l => {
      const arr = valores[chave(g.categoria_id, l.subcategoria_id)] || []
      arr.forEach((v, i) => { t[g.lado][i] += num(v) })
    }))
    return t
  }, [grade, valores])

  if (carregando || !grade) return <Spinner />
  if (!grade.grupos.length) return <Vazio msg="Nenhuma categoria cadastrada no financeiro." />

  const secoes = [['ENTRADA', 'Receitas'], ['SAIDA', 'Despesas']]
  const resultado = totais.ENTRADA.map((v, i) => v - totais.SAIDA[i])
  const cellIn = { ...inputStyle, width: 92, padding: '6px 8px', textAlign: 'right', fontSize: 12 }
  const th = { padding: '8px 6px', fontSize: 11, fontWeight: 700, color: MUTED, textAlign: 'right', whiteSpace: 'nowrap' }
  const td = { padding: '4px 6px', textAlign: 'right', fontSize: 12, color: '#f1f5f9', whiteSpace: 'nowrap' }
  const tdNome = { padding: '6px 10px', fontSize: 13, color: '#f1f5f9', whiteSpace: 'nowrap', position: 'sticky', left: 0, background: '#1a0a2e', zIndex: 1 }

  const inputMes = (k, i, label) => (
    <input inputMode="decimal" aria-label={label} value={valores[k]?.[i] ?? ''} disabled={!editavel}
      onChange={e => editar(k, i, e.target.value)} style={{ ...cellIn, opacity: editavel ? 1 : 0.7 }} />
  )
  const inputAnual = (k, label) => (
    <InputAnual key={`${k}-${soma(valores[k] || []).toFixed(2)}`} valor={soma(valores[k] || [])} disabled={!editavel}
      label={label} onConfirmar={v => editarAnual(k, v)} style={{ ...cellIn, width: 104, fontWeight: 700 }} />
  )

  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
        <p style={{ fontSize: 12, color: MUTED, margin: 0, maxWidth: 640 }}>
          {editavel
            ? 'Digite mês a mês, ou o valor da coluna Anual (é dividido em 12, a sobra dos centavos vai para dezembro). Subcategoria: lançamento sem subcategoria cai na linha "Geral".'
            : 'Plano aprovado ou arquivado: somente leitura. Para alterar, use "Revisar (nova versão)".'}
        </p>
        {editavel && (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button onClick={copiarRealizado} disabled={salvando || sujo} title={sujo ? 'Salve a grade antes' : ''} style={{ ...btnSec, opacity: sujo ? 0.5 : 1 }}>📥 Usar realizado de {plano.ano - 1}</button>
            <button onClick={abrirReajuste} disabled={salvando || sujo} title={sujo ? 'Salve a grade antes' : ''} style={{ ...btnSec, opacity: sujo ? 0.5 : 1 }}>📈 Reajustar %</button>
          </div>
        )}
      </div>

      {/* Desktop — grade categoria × 12 meses */}
      <div className="hidden md:block" style={{ overflowX: 'auto', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12 }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', background: '#1a0a2e' }}>
          <thead>
            <tr style={{ background: '#0a0014' }}>
              <th style={{ ...th, textAlign: 'left', position: 'sticky', left: 0, background: '#0a0014', zIndex: 2, minWidth: 190, paddingLeft: 10 }}>Categoria</th>
              {MESES.map(m => <th key={m} style={th}>{m}</th>)}
              <th style={{ ...th, color: '#6b8fff' }}>Anual</th>
            </tr>
          </thead>
          <tbody>
            {secoes.map(([lado, titulo]) => (
              <SecaoGrade key={lado} {...{ lado, titulo, grade, valores, totais, inputMes, inputAnual, td, tdNome }} />
            ))}
            <tr style={{ borderTop: '2px solid rgba(255,255,255,0.1)', background: 'rgba(6,59,248,0.08)' }}>
              <td style={{ ...tdNome, fontWeight: 700, background: '#14082a' }}>Resultado planejado</td>
              {resultado.map((v, i) => <td key={i} style={{ ...td, fontWeight: 700, color: v >= 0 ? VERDE : VERMELHO }}>{formatMoeda(v)}</td>)}
              <td style={{ ...td, fontWeight: 700, color: soma(resultado) >= 0 ? VERDE : VERMELHO }}>{formatMoeda(soma(resultado))}</td>
            </tr>
          </tbody>
        </table>
      </div>

      {/* Mobile — um mês por vez */}
      <div className="md:hidden flex flex-col" style={{ gap: 12 }}>
        <div style={{ display: 'flex', gap: 6, overflowX: 'auto', paddingBottom: 4 }}>
          {MESES.map((m, i) => (
            <button key={m} onClick={() => setMesMobile(i)}
              style={{ ...btn(), padding: '6px 12px', background: mesMobile === i ? '#063BF8' : 'rgba(255,255,255,0.06)', color: mesMobile === i ? '#fff' : MUTED }}>{m}</button>
          ))}
        </div>
        {secoes.map(([lado, titulo]) => (
          <div key={lado} style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}>
              <span style={{ fontWeight: 700, color: lado === 'ENTRADA' ? VERDE : VERMELHO }}>{titulo}</span>
              <span style={{ fontWeight: 700, color: '#f1f5f9' }}>{formatMoeda(totais[lado][mesMobile])}</span>
            </div>
            {grade.grupos.filter(g => g.lado === lado).map(g => (
              <div key={g.categoria_id} style={{ borderTop: '1px solid rgba(255,255,255,0.05)', padding: '8px 0' }}>
                {g.tem_subcategorias && <p style={{ fontSize: 13, fontWeight: 600, color: '#f1f5f9', margin: '0 0 6px' }}>{g.categoria_nome}</p>}
                {g.linhas.map(l => {
                  const k = chave(g.categoria_id, l.subcategoria_id)
                  return (
                    <div key={k} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px 12px', alignItems: 'center', marginBottom: 6 }}>
                      <span style={{ fontSize: 13, color: g.tem_subcategorias ? MUTED : '#f1f5f9', paddingLeft: g.tem_subcategorias ? 10 : 0 }}>{l.nome}</span>
                      {inputMes(k, mesMobile, `${l.nome} ${MESES[mesMobile]}`)}
                      <span style={{ fontSize: 11, color: '#6b6b8a', paddingLeft: g.tem_subcategorias ? 10 : 0 }}>Anual</span>
                      {inputAnual(k, `${l.nome} anual`)}
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        ))}
        <div style={{ background: 'rgba(6,59,248,0.08)', borderRadius: 12, padding: 16, display: 'flex', justifyContent: 'space-between' }}>
          <span style={{ fontWeight: 700, color: '#f1f5f9' }}>Resultado {MESES[mesMobile]}</span>
          <span style={{ fontWeight: 700, color: resultado[mesMobile] >= 0 ? VERDE : VERMELHO }}>{formatMoeda(resultado[mesMobile])}</span>
        </div>
      </div>
    </>
  )
}

function SecaoGrade({ lado, titulo, grade, valores, totais, inputMes, inputAnual, td, tdNome }) {
  const grupos = grade.grupos.filter(g => g.lado === lado)
  const cor = lado === 'ENTRADA' ? VERDE : VERMELHO
  return (
    <>
      <tr>
        {/* título fixo à esquerda: com colSpan ele rolaria junto com os meses e sumiria */}
        <td style={{ ...tdNome, padding: '12px 10px 6px', fontSize: 12, fontWeight: 800, color: cor, textTransform: 'uppercase', letterSpacing: 0.5, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>{titulo}</td>
        <td colSpan={13} />
      </tr>
      {grupos.map(g => {
        const somaGrupo = Array.from({ length: 12 }, (_, i) =>
          g.linhas.reduce((a, l) => a + num(valores[chave(g.categoria_id, l.subcategoria_id)]?.[i]), 0))
        return [
          g.tem_subcategorias && (
            <tr key={`${g.categoria_id}-h`} style={{ borderTop: '1px solid rgba(255,255,255,0.05)' }}>
              <td style={{ ...tdNome, fontWeight: 600 }}>{g.categoria_nome}{!g.categoria_ativa && <span style={{ color: MUTED, fontSize: 11 }}> (inativa)</span>}</td>
              {somaGrupo.map((v, i) => <td key={i} style={{ ...td, color: MUTED }}>{formatMoeda(v)}</td>)}
              <td style={{ ...td, color: MUTED, fontWeight: 700 }}>{formatMoeda(soma(somaGrupo))}</td>
            </tr>
          ),
          ...g.linhas.map(l => {
            const k = chave(g.categoria_id, l.subcategoria_id)
            const nome = g.tem_subcategorias ? l.nome : g.categoria_nome
            return (
              <tr key={k} style={{ borderTop: g.tem_subcategorias ? 'none' : '1px solid rgba(255,255,255,0.05)' }}>
                <td style={{ ...tdNome, paddingLeft: g.tem_subcategorias ? 26 : 10, color: g.tem_subcategorias ? MUTED : '#f1f5f9' }}>
                  {nome}{!g.tem_subcategorias && !g.categoria_ativa && <span style={{ fontSize: 11 }}> (inativa)</span>}
                </td>
                {MESES.map((m, i) => <td key={i} style={td}>{inputMes(k, i, `${nome} ${m}`)}</td>)}
                <td style={td}>{inputAnual(k, `${nome} anual`)}</td>
              </tr>
            )
          }),
        ]
      })}
      <tr style={{ borderTop: '1px solid rgba(255,255,255,0.1)', background: 'rgba(255,255,255,0.02)' }}>
        <td style={{ ...tdNome, fontWeight: 700, color: cor, background: '#1d0d33' }}>Total {titulo.toLowerCase()}</td>
        {totais[lado].map((v, i) => <td key={i} style={{ ...td, fontWeight: 700 }}>{formatMoeda(v)}</td>)}
        <td style={{ ...td, fontWeight: 700, color: cor }}>{formatMoeda(soma(totais[lado]))}</td>
      </tr>
    </>
  )
}

// Campo anual: edita livre e só distribui nos 12 meses ao confirmar (Enter ou sair do campo).
function InputAnual({ valor, onConfirmar, disabled, label, style }) {
  const [texto, setTexto] = useState(Number(valor).toFixed(2))
  const confirmar = () => { if (num(texto).toFixed(2) !== Number(valor).toFixed(2)) onConfirmar(texto) }
  return (
    <input inputMode="decimal" aria-label={label} value={texto} disabled={disabled}
      onChange={e => setTexto(e.target.value)} onBlur={confirmar}
      onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }}
      style={{ ...style, opacity: disabled ? 0.7 : 1 }} />
  )
}

function ModalReajuste({ onClose, onAplicar, salvando }) {
  const [pct, setPct] = useState('')
  const [lado, setLado] = useState('')
  return (
    <ModalBase titulo="Reajustar o plano" onClose={onClose}>
      <form onSubmit={e => { e.preventDefault(); onAplicar(num(pct), lado) }} className="flex flex-col gap-4">
        <label style={{ fontSize: 13, color: MUTED }}>Percentual (ex.: 5 para +5%, -3 para −3%)
          <input autoFocus inputMode="decimal" required value={pct} onChange={e => setPct(e.target.value)} style={{ ...inputStyle, marginTop: 6 }} />
        </label>
        <label style={{ fontSize: 13, color: MUTED }}>Aplicar em
          <select value={lado} onChange={e => setLado(e.target.value)} style={{ ...inputStyle, marginTop: 6 }}>
            <option value="">Receitas e despesas</option>
            <option value="ENTRADA">Só receitas</option>
            <option value="SAIDA">Só despesas</option>
          </select>
        </label>
        <BotoesModal onCancel={onClose} salvando={salvando} labelConfirmar="📈 Aplicar" />
      </form>
    </ModalBase>
  )
}

// ── Comparativo ──────────────────────────────────────────────────────────
const corDesvio = (m) => (Number(m.desvio) === 0 ? MUTED : m.favoravel ? VERDE : VERMELHO)
const fmtPct = (p) => (p == null ? '—' : `${Number(p) > 0 ? '+' : ''}${Number(p).toFixed(1)}%`)
const fmtDesvio = (v) => `${Number(v) > 0 ? '+' : ''}${formatMoeda(v)}`

function Comparativo({ comp, carregando, mes, setMes, limite, setLimite, recarregar }) {
  return (
    <>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 16 }}>
        <select value={mes} onChange={e => setMes(Number(e.target.value))} aria-label="Mês" style={{ ...inputStyle, width: 'auto' }}>
          {MESES.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
        </select>
        <label style={{ fontSize: 12, color: MUTED, display: 'flex', alignItems: 'center', gap: 6 }}>
          Alerta acima de
          <input type="number" min="0" step="1" value={limite} onChange={e => setLimite(e.target.value)} style={{ ...inputStyle, width: 70 }} aria-label="Limite de desvio em %" />%
        </label>
        <button onClick={recarregar} style={btn()}>Atualizar</button>
      </div>

      {carregando || !comp ? <Spinner /> : (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 12, marginBottom: 18 }}>
            {[['receitas', 'Receitas'], ['despesas', 'Despesas'], ['resultado', 'Resultado']].map(([k, label]) => (
              <CardKpi key={k} label={label} mesLabel={MESES[comp.mes - 1]} dados={comp.totais[k]} />
            ))}
          </div>
          <TabelaComparativo comp={comp} />
        </>
      )}
    </>
  )
}

function CardKpi({ label, mesLabel, dados }) {
  const m = dados.mes
  const a = dados.acumulado
  return (
    <div style={{ background: '#1a0a2e', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, padding: '16px 18px' }}>
      <p style={{ fontSize: 11, fontWeight: 700, color: MUTED, margin: 0, textTransform: 'uppercase', letterSpacing: 0.3 }}>{label} · {mesLabel}</p>
      <p style={{ fontSize: 22, fontWeight: 700, color: '#f1f5f9', margin: '6px 0 2px' }}>{formatMoeda(m.realizado)}</p>
      <p style={{ fontSize: 12, color: MUTED, margin: 0 }}>
        planejado {formatMoeda(m.planejado)} · <span style={{ color: corDesvio(m), fontWeight: 600 }}>{fmtDesvio(m.desvio)} ({fmtPct(m.desvio_pct)})</span>
      </p>
      <p style={{ fontSize: 12, color: MUTED, margin: '6px 0 0' }}>
        No ano até aqui: {formatMoeda(a.realizado)} de {formatMoeda(a.planejado)} · <span style={{ color: corDesvio(a), fontWeight: 600 }}>{fmtPct(a.desvio_pct)}</span>
      </p>
    </div>
  )
}

function TabelaComparativo({ comp }) {
  const secoes = [['receitas', 'Receitas', VERDE], ['despesas', 'Despesas', VERMELHO]]
  const th = { padding: '8px 10px', fontSize: 11, fontWeight: 700, color: MUTED, textAlign: 'right', whiteSpace: 'nowrap' }
  const td = { padding: '7px 10px', textAlign: 'right', fontSize: 13, color: '#f1f5f9', whiteSpace: 'nowrap' }
  const blocoMetrica = (m, bold) => [
    <td key="p" style={{ ...td, color: MUTED }}>{formatMoeda(m.planejado)}</td>,
    <td key="r" style={{ ...td, fontWeight: bold ? 700 : 400 }}>{formatMoeda(m.realizado)}</td>,
    <td key="d" style={{ ...td, color: corDesvio(m), fontWeight: 600 }}>{fmtDesvio(m.desvio)}</td>,
    <td key="pc" style={{ ...td, color: corDesvio(m), fontSize: 12 }}>{fmtPct(m.desvio_pct)}</td>,
  ]
  const alerta = (x) => (x.mes.alerta || x.acumulado.alerta) && <span title="Desvio desfavorável acima do limite" style={{ marginLeft: 6 }}>⚠️</span>

  const linhasMobile = []
  secoes.forEach(([k, titulo, cor]) => {
    linhasMobile.push({ tipo: 'titulo', titulo, cor, k })
    comp[k].forEach(g => linhasMobile.push({ tipo: 'grupo', g, k }))
  })

  return (
    <>
      <div className="hidden md:block" style={{ overflowX: 'auto', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12 }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', background: '#1a0a2e' }}>
          <thead>
            <tr style={{ background: '#0a0014' }}>
              <th rowSpan={2} style={{ ...th, textAlign: 'left', minWidth: 200 }}>Categoria</th>
              <th colSpan={4} style={{ ...th, textAlign: 'center', color: '#f1f5f9' }}>{MESES[comp.mes - 1]}/{comp.plano.ano}</th>
              <th colSpan={4} style={{ ...th, textAlign: 'center', color: '#f1f5f9', borderLeft: '1px solid rgba(255,255,255,0.07)' }}>Acumulado jan–{MESES[comp.mes - 1].toLowerCase()}</th>
              <th rowSpan={2} style={{ ...th, color: '#6b8fff', borderLeft: '1px solid rgba(255,255,255,0.07)' }}>Plano do ano</th>
            </tr>
            <tr style={{ background: '#0a0014' }}>
              {['Planejado', 'Realizado', 'Desvio', '%', 'Planejado', 'Realizado', 'Desvio', '%'].map((h, i) => (
                <th key={i} style={{ ...th, borderLeft: i === 4 ? '1px solid rgba(255,255,255,0.07)' : 'none' }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {secoes.map(([k, titulo, cor]) => (
              [
                <tr key={`${k}-t`}><td colSpan={10} style={{ padding: '12px 10px 6px', fontSize: 12, fontWeight: 800, color: cor, textTransform: 'uppercase', letterSpacing: 0.5, fontFamily: "'Plus Jakarta Sans', sans-serif" }}>{titulo}</td></tr>,
                ...comp[k].flatMap(g => [
                  <tr key={`${k}-${g.categoria_id}`} style={{ borderTop: '1px solid rgba(255,255,255,0.05)' }}>
                    <td style={{ ...td, textAlign: 'left', fontWeight: 600 }}>
                      {g.categoria_nome}{!g.categoria_ativa && g.categoria_id && <span style={{ color: MUTED, fontSize: 11 }}> (inativa)</span>}{alerta(g)}
                    </td>
                    {blocoMetrica(g.mes, true)}
                    {blocoMetrica(g.acumulado)}
                    <td style={{ ...td, color: '#6b8fff' }}>{formatMoeda(g.ano.planejado)}</td>
                  </tr>,
                  ...g.linhas.map(l => (
                    <tr key={`${k}-${g.categoria_id}-${l.subcategoria_id}`}>
                      <td style={{ ...td, textAlign: 'left', paddingLeft: 26, color: MUTED, fontSize: 12 }}>{l.nome}{alerta(l)}</td>
                      {blocoMetrica(l.mes)}
                      {blocoMetrica(l.acumulado)}
                      <td style={{ ...td, color: '#6b8fff', fontSize: 12 }}>{formatMoeda(l.ano.planejado)}</td>
                    </tr>
                  )),
                ]),
                <tr key={`${k}-tot`} style={{ borderTop: '1px solid rgba(255,255,255,0.1)', background: 'rgba(255,255,255,0.02)' }}>
                  <td style={{ ...td, textAlign: 'left', fontWeight: 700, color: cor }}>Total {titulo.toLowerCase()}</td>
                  {blocoMetrica(comp.totais[k].mes, true)}
                  {blocoMetrica(comp.totais[k].acumulado, true)}
                  <td style={{ ...td, color: '#6b8fff', fontWeight: 700 }}>{formatMoeda(comp.totais[k].ano.planejado)}</td>
                </tr>,
              ]
            ))}
            <tr style={{ borderTop: '2px solid rgba(255,255,255,0.1)', background: 'rgba(6,59,248,0.08)' }}>
              <td style={{ ...td, textAlign: 'left', fontWeight: 700 }}>Resultado</td>
              {blocoMetrica(comp.totais.resultado.mes, true)}
              {blocoMetrica(comp.totais.resultado.acumulado, true)}
              <td style={{ ...td, color: '#6b8fff', fontWeight: 700 }}>{formatMoeda(comp.totais.resultado.ano.planejado)}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div className="md:hidden flex flex-col" style={{ gap: 12 }}>
        {linhasMobile.map((x, i) => x.tipo === 'titulo' ? (
          <p key={i} style={{ margin: '6px 0 0', fontSize: 12, fontWeight: 800, color: x.cor, textTransform: 'uppercase', letterSpacing: 0.5 }}>{x.titulo}</p>
        ) : (
          <div key={i} style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, padding: 16 }}>
            <p style={{ margin: '0 0 10px', fontWeight: 600, color: '#f1f5f9' }}>{x.g.categoria_nome}{alerta(x.g)}</p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px 12px' }}>
              <Campo label="Planejado (mês)" valor={formatMoeda(x.g.mes.planejado)} />
              <Campo label="Realizado (mês)" valor={formatMoeda(x.g.mes.realizado)} />
              <Campo label="Desvio (mês)" valor={`${fmtDesvio(x.g.mes.desvio)} · ${fmtPct(x.g.mes.desvio_pct)}`} cor={corDesvio(x.g.mes)} />
              <Campo label="Desvio (acumulado)" valor={`${fmtDesvio(x.g.acumulado.desvio)} · ${fmtPct(x.g.acumulado.desvio_pct)}`} cor={corDesvio(x.g.acumulado)} />
            </div>
            {x.g.linhas.length > 0 && (
              <div style={{ marginTop: 10, borderTop: '1px solid rgba(255,255,255,0.05)', paddingTop: 8 }}>
                {x.g.linhas.map(l => (
                  <div key={l.subcategoria_id ?? 'geral'} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '3px 0' }}>
                    <span style={{ color: MUTED }}>{l.nome}</span>
                    <span style={{ color: '#f1f5f9' }}>{formatMoeda(l.mes.realizado)} <span style={{ color: MUTED }}>/ {formatMoeda(l.mes.planejado)}</span></span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
        {comp.receitas.length + comp.despesas.length === 0 && <Vazio />}
      </div>
    </>
  )
}

function Campo({ label, valor, cor }) {
  return (
    <div>
      <span style={{ color: '#6b6b8a', fontSize: 11 }}>{label}</span><br />
      <span style={{ color: cor || '#e2d9f3', fontSize: 13, fontWeight: cor ? 600 : 400 }}>{valor}</span>
    </div>
  )
}

import { useState } from 'react'

// Agrupamento mensal com abre/fecha, no mesmo padrão do Fluxo de Caixa:
// um card, uma linha por mês (▶/▼), clicar abre os lançamentos daquele mês.
// Um mês aberto por vez; o primeiro da lista já vem aberto.

const MESES_PT = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']

export function nomeMes(chave) {
  const [ano, mes] = chave.split('-')
  return MESES_PT[parseInt(mes) - 1] + ' ' + ano
}

// lista → [{ chave: 'AAAA-MM', itens }], ordem 'asc' (agenda) ou 'desc' (histórico)
export function agruparPorMes(lista, data, ordem = 'asc') {
  const grupos = {}
  lista.forEach(item => {
    const valor = typeof data === 'function' ? data(item) : item[data]
    if (!valor) return
    const chave = valor.slice(0, 7)
    ;(grupos[chave] ||= []).push(item)
  })
  return Object.keys(grupos)
    .sort((a, b) => ordem === 'desc' ? b.localeCompare(a) : a.localeCompare(b))
    .map(chave => ({ chave, itens: grupos[chave] }))
}

export function MesesColapsaveis({ meses, resumo, children, rodape }) {
  // undefined = ainda não mexeu (abre o primeiro); null = tudo fechado
  const [aberto, setAberto] = useState(undefined)
  const atual = aberto === undefined ? meses[0]?.chave : aberto

  return (
    <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.07)', borderRadius: 12, overflow: 'hidden', marginBottom: 24 }}>
      {meses.map(({ chave, itens }, i) => {
        const estaAberto = atual === chave
        return (
          <div key={chave} data-testid="mes-colapsavel" data-titulo={nomeMes(chave)} data-n={itens.length} data-aberto={estaAberto ? 'sim' : 'nao'}>
            <div
              role="button"
              tabIndex={0}
              aria-expanded={estaAberto}
              onClick={() => setAberto(estaAberto ? null : chave)}
              onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setAberto(estaAberto ? null : chave) } }}
              style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', padding: '12px 20px', borderTop: i ? '1px solid rgba(255,255,255,0.05)' : 'none', cursor: 'pointer', transition: 'background 0.15s', background: estaAberto ? 'rgba(255,255,255,0.04)' : 'transparent' }}
              onMouseEnter={e => { if (!estaAberto) e.currentTarget.style.background = 'rgba(255,255,255,0.03)' }}
              onMouseLeave={e => { if (!estaAberto) e.currentTarget.style.background = 'transparent' }}>
              <span style={{ color: '#f1f5f9', fontWeight: 600, fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 10, color: '#6b6b8a', width: 10 }}>{estaAberto ? '▼' : '▶'}</span>
                {nomeMes(chave)}
                <span style={{ fontSize: 11, color: '#6b6b8a', fontWeight: 500 }}>({itens.length})</span>
              </span>
              <span style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap', fontSize: 13, fontWeight: 700 }}>
                {resumo(itens, chave)}
              </span>
            </div>
            {estaAberto && (
              <div style={{ background: 'rgba(0,0,0,0.15)', borderTop: '1px solid rgba(255,255,255,0.04)' }}>
                {children(itens, chave)}
              </div>
            )}
          </div>
        )
      })}
      {rodape}
    </div>
  )
}

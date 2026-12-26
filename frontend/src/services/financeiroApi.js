import api from './api'

const f     = (url, params) => api.get(`/financeiro${url}`, { params })
const post  = (url, data)   => api.post(`/financeiro${url}`, data)
const patch = (url, data)   => api.patch(`/financeiro${url}`, data)
const del   = (url)         => api.delete(`/financeiro${url}`)

export const financeiroApi = {
  // Categorias
  listarCategorias:      (p) => f('/categorias/', p),
  criarCategoria:        (d) => post('/categorias/', d),
  editarCategoria:       (id, d) => patch(`/categorias/${id}/`, d),

  // Contas
  listarContas:          (p) => f('/contas/', p),
  criarConta:            (d) => post('/contas/', d),
  editarConta:           (id, d) => patch(`/contas/${id}/`, d),
  deletarConta:          (id) => del(`/contas/${id}/`),

  // Aportes
  listarAportes:         (p) => f('/aportes/', p),
  criarAporte:           (d) => post('/aportes/', d),
  editarAporte:          (id, d) => patch(`/aportes/${id}/`, d),
  deletarAporte:         (id) => del(`/aportes/${id}/`),
  aportesPdf:            (p) => api.get('/financeiro/aportes/pdf/', { params: p, responseType: 'blob' }),

  // Receitas
  listarReceitas:        (p) => f('/receitas/', p),
  buscarReceita:         (id) => f(`/receitas/${id}/`),
  criarReceita:          (d) => post('/receitas/', d),
  editarReceita:         (id, d) => patch(`/receitas/${id}/`, d),
  deletarReceita:        (id) => del(`/receitas/${id}/`),
  marcarRecebido:        (id, d) => patch(`/receitas/${id}/receber/`, d),
  gerarRecibo:           (id) => api.get(`/financeiro/receitas/${id}/recibo/`, { responseType: 'blob' }),
  receitasPdf:           (p) => api.get('/financeiro/receitas/pdf/', { params: p, responseType: 'blob' }),

  // Despesas
  listarDespesas:        (p) => f('/despesas/', p),
  buscarDespesa:         (id) => f(`/despesas/${id}/`),
  criarDespesa:          (d) => post('/despesas/', d),
  editarDespesa:         (id, d) => patch(`/despesas/${id}/`, d),
  deletarDespesa:        (id) => del(`/despesas/${id}/`),
  marcarPago:            (id, d) => patch(`/despesas/${id}/pagar/`, d),
  estornarDespesa:       (id, d) => post(`/despesas/${id}/estornar/`, d),
  despesasPdf:           (p) => api.get('/financeiro/despesas/pdf/', { params: p, responseType: 'blob' }),
  transferir:            (id, d) => post(`/contas/${id}/transferir/`, d),
  listarFornecedores:    (p) => f('/fornecedores/', p),
  criarFornecedor:       (d) => post('/fornecedores/', d),
  editarFornecedor:      (id, d) => patch(`/fornecedores/${id}/`, d),
  deletarFornecedor:     (id) => del(`/fornecedores/${id}/`),

  // Livro Caixa
  listarLivroCaixa:      (p) => f('/livro-caixa/', p),
  criarLancamento:       (d) => post('/livro-caixa/', d),
  totaisLivroCaixa:      (p) => f('/livro-caixa/totais/', p),
  extratoConta:          (p) => f('/livro-caixa/extrato/', p),
  estornar:              (id, d) => post(`/livro-caixa/${id}/estornar/`, d),
  livroCaixaPdf:         (p) => api.get('/financeiro/livro-caixa/pdf/', { params: p, responseType: 'blob' }),

  // Conciliação Bancária
  listarConciliacoes:          (p) => f('/conciliacoes/', p),
  detalharConciliacao:         (id) => f(`/conciliacoes/${id}/`),
  processarConciliacao:        (d) => post('/conciliacoes/processar/', d),
  uploadConciliacao:           (formData) => api.post('/financeiro/conciliacoes/upload/', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }),
  confirmarConciliacao:        (id, d) => post(`/conciliacoes/${id}/confirmar/`, d),
  listarConciliacoesPendentes: () => f('/conciliacoes/pendentes/'),

  // Padrões seguros de conciliação
  listarPadroesSeguros:  (p) => f('/padroes-seguros-conciliacao/', p),
  criarPadraoSeguro:     (d) => post('/padroes-seguros-conciliacao/', d),
  deletarPadraoSeguro:   (id) => del(`/padroes-seguros-conciliacao/${id}/`),

  // Helpers para selects em formularios financeiros
  listarClientesOpts:    (p) => api.get('/clientes/', { params: p }),
  listarOSOpts:          (p) => api.get('/os/', { params: p }),

  // Views calculadas
  dashboard:             ()  => f('/dashboard/'),
  fluxoCaixa:            (p) => f('/fluxo-caixa/', p),
  fluxoCaixaPdf:         (p) => api.get('/financeiro/fluxo-caixa/pdf/', { params: p, responseType: 'blob' }),
  dre:                   (p) => f('/dre/', p),
  drePdf:                (p) => api.get('/financeiro/dre/pdf/', { params: p, responseType: 'blob' }),
  receitaPorCliente:     (p) => f('/receita-por-cliente/', p),
  receitaPorClientePdf:  (p) => api.get('/financeiro/receita-por-cliente/pdf/', { params: p, responseType: 'blob' }),
  balanco:               (p) => f('/balanco/', p),
  balancoPdf:            (p) => api.get('/financeiro/balanco/pdf/', { params: p, responseType: 'blob' }),
  fluxoProjetado:        ()  => f('/fluxo-projetado/'),
  indicadoresCfo:        ()  => f('/indicadores/'),
  indicadoresCfoPdf:     ()  => api.get('/financeiro/indicadores/pdf/', { responseType: 'blob' }),

  // Planejamento orçamentário (Planejado x Realizado, competência)
  listarPlanos:          (p) => f('/planos-orcamentarios/', p),
  criarPlano:            (d) => post('/planos-orcamentarios/', d),
  editarPlano:           (id, d) => patch(`/planos-orcamentarios/${id}/`, d),
  excluirPlano:          (id) => del(`/planos-orcamentarios/${id}/`),
  gradePlano:            (id) => f(`/planos-orcamentarios/${id}/grade/`),
  salvarGradePlano:      (id, itens) => api.put(`/financeiro/planos-orcamentarios/${id}/grade/`, { itens }),
  comparativoPlano:      (id, p) => f(`/planos-orcamentarios/${id}/comparativo/`, p),
  aprovarPlano:          (id) => post(`/planos-orcamentarios/${id}/aprovar/`, {}),
  novaVersaoPlano:       (id) => post(`/planos-orcamentarios/${id}/nova-versao/`, {}),
  copiarRealizadoPlano:  (id, d) => post(`/planos-orcamentarios/${id}/copiar-realizado/`, d),
  reajustarPlano:        (id, d) => post(`/planos-orcamentarios/${id}/reajustar/`, d),
}

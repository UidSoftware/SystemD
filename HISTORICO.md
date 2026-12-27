# HISTÓRICO — SystemD

Registro do que foi feito (o CLAUDE.md guarda só regra viva). Entradas antigas estão no próprio CLAUDE.md, seções datadas.

## 26/12/2026 — Meses colapsáveis (padrão do Fluxo de Caixa)

Mudança direta autorizada pelo Luiz em 26/12/2026 (fora da esteira).

- Componente novo `components/sistema/MesesColapsaveis.jsx` (`MesesColapsaveis`, `agruparPorMes`, `nomeMes`): card único, uma linha por mês com ▶/▼, quantidade e resumo; um mês aberto por vez, o primeiro já vem aberto.
- Aplicado em Contas a Pagar e a Receber (por vencimento, mais antigo primeiro), Aportes e Livro Caixa (mais recente primeiro) e no histórico da Conciliação (por mês de referência do extrato; resumo considera o processamento mais recente de cada conta).
- Livro Caixa: saiu a tabela paginada; cada mês mostra entradas e saídas sem estornados (igual ao Fluxo de Caixa); estornar continua só para ADMIN.
- Bug: histórico da Conciliação mostrava só os 20 extratos mais recentes (API pagina de 20; produção tem 245). Agora busca todas as páginas.
- Validação: `vite build`; Chromium 1366 e 375 nas 5 telas (28/28); regressão Aportes 13/13 e Planejado x Realizado 28/28.

## 26/12/2026 — Aportes no padrão de cards

Mudança direta autorizada pelo Luiz em 26/12/2026 (fora da esteira).

- Aba Aportes saiu da tabela para o padrão de Contas a Pagar/Receber: card por mês (mais recente primeiro, é histórico) com total do mês, total geral no topo, filtro por tipo e busca, campo Observações no formulário.
- Bug: a lista mostrava só os 20 primeiros (API pagina de 20; produção tem 23). Agora busca todas as páginas.
- Bug: data padrão do novo aporte vinha em UTC (depois das 21h em Brasília caía no dia seguinte). Agora usa a data local. O mesmo `toISOString().slice(0,10)` existe em outras 8 telas (pendência).
- Botões Novo/Editar só para ADMIN (o backend já só aceitava escrita do ADMIN; os outros perfis viam o botão e tomavam 403).
- Validação: `vite build`; Chromium 1366 e 375 com 25 aportes (2 páginas) e fuso de Brasília: 13/13; regressão do Planejado x Realizado 28/28.

## 26/12/2026 — Planejado x Realizado: aviso "Tudo salvo"

Mudança direta autorizada pelo Luiz em 26/12/2026 (fora da esteira).

- No modo Planejar, ao lado do "Salvar grade": "✓ Tudo salvo", "● Alterações não salvas" ou "Salvando…". O botão apagado depois do "Usar realizado"/"Reajustar %" parecia travado; essas ações já gravam no banco.
- Validação: `vite build`; Chromium 1366 e 375 no fluxo real (28/28, com 3 passos novos do aviso).

## 26/12/2026 — Planejado x Realizado (plano orçamentário)

Mudança direta autorizada pelo Luiz em 26/12/2026 (fora da esteira; SystemD é a exceção permanente).

- App novo `planejamento` (nome evita confusão com `orcamentos`, que é proposta comercial): `PlanoOrcamentario` (ano, versão, status RASCUNHO/APROVADO/ARQUIVADO) e `PlanoOrcamentarioItem` (categoria, subcategoria opcional, mês, valor planejado). Soft delete, DecimalField, constraints no banco (um aprovado por ano; item único por plano/categoria/subcategoria/mês).
- Realizado calculado por competência (`referencia_mes`) com os mesmos filtros do DRE; não é gravado. Conferido em produção (só leitura): bate com o DRE mês a mês em 2025 e 2026.
- Tela: aba "Planejado x Realizado" no Financeiro (e no menu da Contabilidade, só leitura). Grade 12 meses com coluna Anual (divide em 12, sobra de centavos em dezembro), copiar realizado do ano anterior, reajuste %, aprovar, revisar com nova versão. Comparativo do mês, acumulado e ano, com cor pelo efeito e alerta acima do limite (padrão 10%).
- Decisões contra o prompt original do Claude chat: realizado por competência (não LivroCaixa/caixa), sem cenários e sem justificativa de desvio nesta versão (pendências).
- Validação: 24 testes novos, suíte inteira 177/177 em Postgres descartável; `vite build`; Chromium 1366 e 375 no fluxo real (25/25 passos).

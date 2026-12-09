import { useId, useState } from 'react'
import Cartao from '../Cartao'
import useAcao from '../../hooks/useAcao'
import { montarCaminho, solicitar } from '../../servicos/api'
import { filtrarProdutos } from '../../servicos/busca'
import { formatarData, rotuloProduto } from '../../servicos/formatacao'

const MAXIMO_SELECIONADOS = 20
const EXIBIDOS = 10

// Seleciona produtos de uma fábrica e consulta o que costuma ser comprado junto na base.
export default function ComprasConjuntas({ cliente }) {
  const id = useId()
  const produtos = cliente.produtos_comprados || []
  const fabricas = [...new Map(produtos.map((p) => [p.fabrica_id, p.fabrica])).entries()]
  const [fabrica, definirFabrica] = useState(fabricas[0]?.[0] ?? null)
  const [selecionados, definirSelecionados] = useState(new Set())
  const [termo, definirTermo] = useState('')
  const [limite, definirLimite] = useState(EXIBIDOS)
  const [sugestoes, definirSugestoes] = useState(null)
  const acao = useAcao()

  const daFabrica = produtos.filter((p) => p.fabrica_id === fabrica)
  const encontrados = filtrarProdutos(daFabrica, termo)
  const cheio = selecionados.size >= MAXIMO_SELECIONADOS

  function trocarFabrica(valor) {
    definirFabrica(Number(valor)); definirSelecionados(new Set()); definirTermo('')
    definirLimite(EXIBIDOS); definirSugestoes(null); acao.definirErro('')
  }
  function marcar(produtoId) {
    definirSugestoes(null)
    definirSelecionados((antes) => {
      const novo = new Set(antes)
      if (novo.has(produtoId)) novo.delete(produtoId)
      else if (novo.size < MAXIMO_SELECIONADOS) novo.add(produtoId)
      return novo
    })
  }
  async function consultar(e) {
    e.preventDefault()
    await acao.executar(async () => {
      definirSugestoes(await solicitar(montarCaminho('/clientes/cross-selling', { cliente_id: cliente.cliente_id }),
        { method: 'POST', body: [...selecionados] }))
    })
  }

  return <Cartao id="ficha-conjuntas" titulo="Compras conjuntas" className="compras-conjuntas"
    descricao="Selecione produtos de uma fábrica para ver o que costuma ser comprado no mesmo pedido.">
    <details className="entenda-indicador"><summary>Como as sugestões são calculadas?</summary>
      <p>São analisados os pedidos da fábrica na base, de todos os clientes, com itens conhecidos. Um pedido conta quando
        contém pelo menos um dos produtos selecionados. Exige pelo menos 5 pedidos, confiança mínima de 20% e lift maior que 1.
        Confiança é a parcela desses pedidos que também tem o produto sugerido; lift compara essa parcela com a frequência
        geral do produto. As medidas indicam ocorrência conjunta, não probabilidade de venda.</p>
    </details>
    {!produtos.length ? <p>Não há produtos com itens conhecidos neste escopo para selecionar.</p>
      : <form onSubmit={consultar}>
        <fieldset disabled={acao.executando}>
          <legend>Produtos selecionados</legend>
          {fabricas.length > 1 && <label htmlFor={`${id}-fabrica`}>Fábrica
            <select id={`${id}-fabrica`} value={fabrica ?? ''} onChange={(e) => trocarFabrica(e.target.value)}>
              {fabricas.map(([fid, nome]) => <option key={fid} value={fid}>{nome}</option>)}
            </select>
          </label>}
          <label htmlFor={`${id}-busca`}>Buscar produto da fábrica
            <input id={`${id}-busca`} type="search" value={termo} placeholder="Código ou nome"
              onChange={(e) => { definirTermo(e.target.value); definirLimite(EXIBIDOS) }} />
          </label>
          <p aria-live="polite">{selecionados.size} de até {MAXIMO_SELECIONADOS} produtos selecionados.
            {cheio && ' Limite atingido: desmarque um produto para escolher outro.'}</p>
          <ul>{encontrados.slice(0, limite).map((p) => <li key={p.produto_id}>
            <label><input type="checkbox" checked={selecionados.has(p.produto_id)}
              disabled={cheio && !selecionados.has(p.produto_id)} onChange={() => marcar(p.produto_id)} />
              <span>{rotuloProduto(p)} · {p.nome}<br /><small>Última compra conhecida: {formatarData(p.ultima_compra)}</small></span>
            </label>
          </li>)}</ul>
          {!encontrados.length && <p>Nenhum produto encontrado para “{termo}”.</p>}
          {encontrados.length > limite && <button type="button" className="botao-secundario"
            onClick={() => definirLimite((n) => n + EXIBIDOS)}>Mostrar mais produtos ({encontrados.length - limite})</button>}
          <div className="filtros-comerciais">
            <button className="botao-principal" disabled={!selecionados.size}>
              {acao.executando ? 'Consultando…' : 'Ver compras conjuntas'}</button>
            {selecionados.size > 0 && <button type="button" className="botao-texto"
              onClick={() => { definirSelecionados(new Set()); definirSugestoes(null) }}>Limpar seleção</button>}
          </div>
        </fieldset>
      </form>}
    {acao.erro && <p role="alert">{acao.erro}</p>}
    {sugestoes && <section aria-label="Sugestões por compras conjuntas" className="resultado-conjuntas">
      <h3>Sugestões para complementar a oferta</h3>
      {!sugestoes.length
        ? <p>Nenhuma associação atende aos critérios com o histórico disponível.</p>
        : <>
          <p>Base: {sugestoes[0].pedidos_analisados} pedidos da fábrica com itens conhecidos, dos quais
            {' '}{sugestoes[0].pedidos_com_antecedente} contêm pelo menos um produto selecionado.</p>
          <ul>{sugestoes.map((s) => <li key={s.produto_id}>
            <strong>{rotuloProduto(s)}</strong><p>{s.nome}</p>
            <p>Comprado junto em {s.ocorrencias_conjuntas} de {s.pedidos_com_antecedente} pedidos ·
              {' '}confiança {s.confianca_pct}% · suporte {s.suporte_pct}% · lift {s.lift}</p>
          </li>)}</ul>
          <p className="nota-painel">Confira o segmento e as condições do cliente antes de oferecer.</p>
        </>}
    </section>}
  </Cartao>
}

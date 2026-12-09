import { useState } from 'react'
import Cartao from '../componentes/Cartao'
import EstadoConsulta from '../componentes/EstadoConsulta'
import Pagina from '../componentes/Pagina'
import Tabela from '../componentes/Tabela'
import useAcao from '../hooks/useAcao'
import useDados from '../hooks/useDados'
import { solicitar } from '../servicos/api'

const perfis = { admin: 'Administrador', gestor: 'Gestor', vendedor: 'Vendedor' }

export default function Usuarios({ vendedores = [], usuarioAtual }) {
  const [versao, definirVersao] = useState(0)
  const [edicoes, definirEdicoes] = useState({})
  const [sucesso, definirSucesso] = useState('')
  const acao = useAcao()
  const usuarios = useDados('/auth/usuarios', versao)

  async function aprovar(id) {
    definirSucesso('')
    if (await acao.executar(() => solicitar(`/auth/usuarios/${id}/aprovar`, { method: 'POST' }))) definirVersao((v) => v + 1)
  }

  const atual = (u) => edicoes[u.id] || { perfil: u.perfil, vendedor_id: u.vendedor_id ? String(u.vendedor_id) : '' }
  const editar = (u, campos) => { definirSucesso(''); definirEdicoes((e) => ({ ...e, [u.id]: { ...atual(u), ...campos } })) }
  const alterado = (u) => {
    const e = edicoes[u.id]
    return e && (e.perfil !== u.perfil || (e.perfil === 'vendedor' && e.vendedor_id !== String(u.vendedor_id ?? '')))
  }

  async function salvar(u) {
    const { perfil, vendedor_id } = atual(u)
    if (perfil === 'vendedor' && !vendedor_id) { acao.definirErro(`Escolha o vendedor vinculado a ${u.nome}.`); return }
    const ok = await acao.executar(() => solicitar(`/auth/usuarios/${u.id}/acesso`, {
      method: 'PUT', body: { perfil, vendedor_id: perfil === 'vendedor' ? Number(vendedor_id) : null },
    }))
    if (ok) {
      definirEdicoes((e) => { const resto = { ...e }; delete resto[u.id]; return resto })
      definirSucesso(`Acesso de ${u.nome} atualizado. A mudança vale a partir do próximo acesso do usuário.`)
      definirVersao((v) => v + 1)
    }
  }

  return (
    <Pagina titulo="Usuários" descricao="Aprove solicitações de acesso e defina o perfil de cada pessoa da equipe.">
      <Cartao titulo="Acesso da equipe">
        <EstadoConsulta carregando={usuarios.carregando} erro={acao.erro || usuarios.erro} aoTentar={() => { acao.definirErro(''); usuarios.tentarNovamente() }} />
        {sucesso && <p role="status">{sucesso}</p>}
        {usuarios.dados && (
          <Tabela colunas={['Nome', 'E-mail', 'Situação', 'Perfil', 'Vendedor', 'Ação']}>
            {usuarios.dados.map((u) => {
              const { perfil, vendedor_id } = atual(u)
              const proprio = u.email === usuarioAtual?.email
              return (
                <tr key={u.id}><th>{u.nome}</th><td>{u.email}</td><td>{u.aprovado ? 'Aprovado' : 'Pendente'}</td>
                  <td>
                    <select aria-label={`Perfil de ${u.nome}`} value={perfil} disabled={proprio || acao.executando}
                      title={proprio ? 'Você não pode alterar o próprio perfil.' : undefined}
                      onChange={(e) => editar(u, { perfil: e.target.value })}>
                      {Object.entries(perfis).map(([id, nome]) => <option key={id} value={id}>{nome}</option>)}
                    </select>
                  </td>
                  <td>
                    {perfil === 'vendedor'
                      ? <select aria-label={`Vendedor de ${u.nome}`} value={vendedor_id} disabled={acao.executando}
                          onChange={(e) => editar(u, { vendedor_id: e.target.value })}>
                          <option value="">Escolha o vendedor</option>
                          {vendedores.map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
                        </select>
                      : '—'}
                  </td>
                  <td className="acoes-usuario">
                    {!u.aprovado && <button className="botao-secundario" disabled={acao.executando} onClick={() => aprovar(u.id)}>Aprovar</button>}
                    {alterado(u) && <button className="botao-secundario" disabled={acao.executando} onClick={() => salvar(u)}>Salvar</button>}
                  </td>
                </tr>
              )
            })}
          </Tabela>
        )}
        <p className="nota-painel">Usuários com perfil <strong>Vendedor</strong> entram direto na tela <strong>Hoje</strong>, com os alertas da carteira do vendedor vinculado.</p>
      </Cartao>
    </Pagina>
  )
}

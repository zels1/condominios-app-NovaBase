import { useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import { useCondo } from '../lib/CondoContext'
import Modal from '../components/Modal'
import OwnerAccess, { generatePassword } from '../components/OwnerAccess'

// Utilizadores da plataforma (só super_admin): criar, atribuir permissões, apagar e gerir o acesso.

const ROLE_LABELS = { owner: 'Condómino', admin: 'Administrador', super_admin: 'Super administrador' }
const ROLE_HELP = {
  owner: 'Vê as suas frações, quotas, documentos e ocorrências do prédio.',
  admin: 'Gere os condomínios que lhe forem atribuídos (frações, condóminos, quotas, despesas, assembleias…).',
  super_admin: 'Acesso total: todos os condomínios, utilizadores, cópias de segurança e restauro.',
}

export default function PlatformUsers() {
  const { me, reload: reloadContext } = useCondo()
  const [users, setUsers] = useState(null)
  const [condos, setCondos] = useState([])
  const [err, setErr] = useState(null)
  const [notice, setNotice] = useState(null)
  const [text, setText] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [editing, setEditing] = useState(null) // utilizador | 'new'
  const [accessOf, setAccessOf] = useState(null)

  async function load() {
    try {
      const [u, c] = await Promise.all([api.get('/platform/users'), api.get('/platform/users/condominiums')])
      setUsers(u); setCondos(c)
    } catch (e) { setErr(e.message) }
  }
  useEffect(() => { if (me?.role === 'super_admin') load() }, [me?.role])

  const shown = useMemo(() => (users || []).filter((u) => {
    if (roleFilter && u.role !== roleFilter) return false
    const q = text.trim().toLowerCase()
    return !q || [u.full_name, u.email, u.phone, ...u.condominiums.map((c) => c.name)].some((v) => (v || '').toLowerCase().includes(q))
  }), [users, text, roleFilter])

  if (me?.role !== 'super_admin') return <div className="empty">Só o administrador principal da plataforma (super_admin) pode gerir utilizadores.</div>

  async function remove(u) {
    const extra = []
    if (u.condominiums.length) extra.push(`Os condomínios ${u.condominiums.map((c) => c.name).join(', ')} ficam sem administrador (só o super administrador os gere) até os atribuíres a outra pessoa.`)
    if (u.fractions.length) extra.push(`Deixa de ser proprietário de ${u.fractions.length} fração(ões); se houver comproprietários, as partes são reajustadas.`)
    if (!window.confirm(`Apagar ${u.full_name} (${u.email})?\n\n${extra.join('\n')}\nO acesso à aplicação é apagado. O histórico (quotas, pagamentos, ocorrências) mantém-se.\n\nEsta ação não pode ser desfeita.`)) return
    setErr(null); setNotice(null)
    try {
      const r = await api.del(`/platform/users/${u.id}`)
      setNotice(`${u.full_name} foi apagado.${r.login_deleted ? '' : ' Atenção: não foi possível apagar a conta de login no Supabase — apaga-a lá manualmente.'}`)
      await load(); await reloadContext()
    } catch (e) { setErr(e.message) }
  }

  const counts = (users || []).reduce((acc, u) => { acc[u.role] = (acc[u.role] || 0) + 1; return acc }, {})

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1>Utilizadores</h1>
          <p className="subtitle">Todas as pessoas com ficha na plataforma: tipo de conta, condomínios que administram e acesso à aplicação.</p>
        </div>
        <button className="btn" onClick={() => setEditing('new')}>+ Novo utilizador</button>
      </div>

      {err && <div className="msg error">{err}</div>}
      {notice && <div className="msg success">{notice}</div>}

      <div className="stat-grid">
        <div className="card stat"><span className="label">Super administradores</span><span className="value">{counts.super_admin || 0}</span></div>
        <div className="card stat"><span className="label">Administradores</span><span className="value">{counts.admin || 0}</span></div>
        <div className="card stat"><span className="label">Condóminos</span><span className="value">{counts.owner || 0}</span></div>
      </div>

      <div className="card">
        <div className="toolbar">
          <div className="field" style={{ flex: 1, minWidth: 200 }}>
            <label htmlFor="u-text">Procurar</label>
            <input id="u-text" type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Nome, email, condomínio…" />
          </div>
          <div className="field" style={{ width: 210 }}>
            <label htmlFor="u-role">Tipo de conta</label>
            <select id="u-role" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}>
              <option value="">Todos</option>
              {Object.entries(ROLE_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
        </div>
        {!users ? <p className="hint">A carregar…</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Nome</th><th>Tipo de conta</th><th>Permissões</th><th>Acesso</th><th></th></tr></thead>
              <tbody>
                {shown.map((u) => (
                  <tr key={u.id}>
                    <td style={{ minWidth: 180 }}>
                      <strong>{u.full_name}</strong>{u.id === me.id && <span className="hint"> (tu)</span>}
                      <div className="hint" style={{ margin: 0, overflowWrap: 'anywhere' }}>{u.email}</div>
                    </td>
                    <td>
                      <span className={`badge${u.role === 'owner' ? '' : ' ok'}`}>{ROLE_LABELS[u.role] || u.role}</span>
                      {!u.is_active && <div><span className="badge danger" style={{ marginTop: '.25rem' }}>desativado</span></div>}
                    </td>
                    <td style={{ fontSize: '.88rem', minWidth: 160 }}>
                      {u.role === 'super_admin' && 'Todos os condomínios'}
                      {u.role === 'admin' && (u.condominiums.length ? u.condominiums.map((c) => c.name).join(', ') : <span className="hint">Nenhum condomínio atribuído</span>)}
                      {u.role === 'owner' && (u.fractions.length
                        ? u.fractions.map((f) => `${f.fraction} (${f.condominium})`).join(', ')
                        : <span className="hint">Sem frações</span>)}
                    </td>
                    <td>{u.has_login ? <span className="badge income">Tem acesso</span> : <span className="badge">Sem acesso</span>}</td>
                    <td>
                      <div className="row" style={{ gap: '.3rem', flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                        <button className="btn secondary small" onClick={() => setAccessOf(u)} title="Criar acesso, mudar palavra-passe ou apagar acesso">🔑 Acesso</button>
                        <button className="btn secondary small" onClick={() => setEditing(u)}>Editar</button>
                        {u.id !== me.id && <button className="btn danger small" onClick={() => remove(u)}>Apagar</button>}
                      </div>
                    </td>
                  </tr>
                ))}
                {shown.length === 0 && <tr><td colSpan={5} className="empty">Nenhum utilizador encontrado.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {editing && (
        <Modal title={editing === 'new' ? 'Novo utilizador' : `Editar — ${editing.full_name}`} wide onClose={() => setEditing(null)}>
          <UserForm user={editing === 'new' ? null : editing} condos={condos} isSelf={editing !== 'new' && editing.id === me.id}
            onCancel={() => setEditing(null)}
            onSaved={async (text) => { setEditing(null); setNotice(text); await load(); await reloadContext() }} />
        </Modal>
      )}
      {accessOf && (
        <Modal title="Acesso à aplicação" onClose={() => setAccessOf(null)}>
          <OwnerAccess owner={accessOf} basePath={`/platform/users/${accessOf.id}`} isSelf={accessOf.id === me.id} onChanged={load} />
        </Modal>
      )}
    </div>
  )
}

function UserForm({ user, condos, isSelf, onCancel, onSaved }) {
  const isNew = !user
  const [form, setForm] = useState({
    full_name: user?.full_name || '', email: user?.email || '', phone: user?.phone || '',
    role: user?.role || 'owner', is_active: user?.is_active ?? true,
    condominium_ids: (user?.condominiums || []).map((c) => c.id),
  })
  const [access, setAccess] = useState('password') // password | invite | none (só ao criar)
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [created, setCreated] = useState(null)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))

  function toggleCondo(id) {
    setForm((f) => ({ ...f, condominium_ids: f.condominium_ids.includes(id) ? f.condominium_ids.filter((x) => x !== id) : [...f.condominium_ids, id] }))
  }

  const takenFromOthers = condos.filter((c) => form.condominium_ids.includes(c.id) && c.admin_user_id && c.admin_user_id !== user?.id)

  async function submit(e) {
    e.preventDefault()
    setErr(null)
    if (isNew && access === 'password' && password.length < 8) { setErr('A palavra-passe tem de ter pelo menos 8 caracteres.'); return }
    if (takenFromOthers.length && !window.confirm(`Cada condomínio tem um só administrador. ${takenFromOthers.map((c) => `${c.name} (agora: ${c.admin_name || '—'})`).join(', ')} passa(m) a ser administrado(s) por esta pessoa. Continuar?`)) return
    setBusy(true)
    const condominium_ids = form.role === 'owner' ? [] : form.condominium_ids
    try {
      if (isNew) {
        const r = await api.post('/platform/users', {
          full_name: form.full_name.trim(), email: form.email.trim(), phone: form.phone.trim() || null, role: form.role,
          condominium_ids, password: access === 'password' ? password : null, send_invite: access === 'invite',
        })
        if (access === 'password') { setCreated({ name: r.user.full_name, email: r.user.email, password }); setBusy(false); return }
        await onSaved(`${r.user.full_name} criado como ${ROLE_LABELS[r.user.role]}.${r.access === 'invited' ? ` Foi enviado um convite para ${r.user.email}.` : r.access === 'reset_sent' ? ` Esta pessoa já tinha conta: foi enviado um email para definir nova palavra-passe.` : ' Ainda sem acesso à aplicação (podes criá-lo em "🔑 Acesso").'}`)
      } else {
        const payload = { full_name: form.full_name.trim(), email: form.email.trim(), phone: form.phone.trim(), condominium_ids }
        if (!isSelf) { payload.role = form.role; payload.is_active = form.is_active }
        const r = await api.put(`/platform/users/${user.id}`, payload)
        await onSaved(`Alterações a ${r.full_name} guardadas.`)
      }
    } catch (e2) { setErr(e2.message); setBusy(false) }
  }

  if (created) {
    return (
      <div className="stack">
        <div className="msg success">
          {created.name} foi criado. Entra na aplicação com o email {created.email} e esta palavra-passe:
          <div className="row" style={{ gap: '.4rem', alignItems: 'center', marginTop: '.4rem' }}>
            <code className="password-shown">{created.password}</code>
            <button type="button" className="btn secondary small" onClick={() => navigator.clipboard?.writeText(created.password)}>Copiar</button>
          </div>
          <div className="hint" style={{ margin: '.4rem 0 0' }}>Guarda-a agora: depois de fechares esta janela já não é possível vê-la.</div>
        </div>
        <div className="modal-actions"><button className="btn small" onClick={() => onSaved(`${created.name} criado com acesso à aplicação.`)}>Concluir</button></div>
      </div>
    )
  }

  return (
    <form onSubmit={submit} className="stack">
      {err && <div className="msg error">{err}</div>}
      <div className="row form-row">
        <div className="field" style={{ flex: 1, minWidth: 200 }}>
          <label htmlFor="pu-name">Nome</label>
          <input id="pu-name" value={form.full_name} onChange={set('full_name')} required maxLength={200} />
        </div>
        <div className="field" style={{ flex: 1, minWidth: 200 }}>
          <label htmlFor="pu-email">Email</label>
          <input id="pu-email" type="email" value={form.email} onChange={set('email')} required />
        </div>
        <div className="field" style={{ width: 170 }}>
          <label htmlFor="pu-phone">Telemóvel</label>
          <input id="pu-phone" value={form.phone} onChange={set('phone')} />
        </div>
      </div>

      <div className="field">
        <label htmlFor="pu-role">Tipo de conta (permissões)</label>
        <select id="pu-role" value={form.role} onChange={set('role')} disabled={isSelf}>
          {Object.entries(ROLE_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <span className="hint" style={{ margin: 0 }}>{isSelf ? 'Não podes mudar o teu próprio tipo de conta.' : ROLE_HELP[form.role]}</span>
      </div>

      {form.role !== 'owner' && (
        <div className="field">
          <label>Condomínios que administra</label>
          {condos.length === 0 && <span className="hint">Ainda não há condomínios.</span>}
          <div className="condo-checks">
            {condos.map((c) => (
              <label key={c.id} className="remember" style={{ margin: 0 }}>
                <input type="checkbox" checked={form.condominium_ids.includes(c.id)} onChange={() => toggleCondo(c.id)} />
                {c.name}
                {c.admin_user_id && c.admin_user_id !== user?.id && <span className="hint" style={{ margin: 0 }}>&nbsp;— atual: {c.admin_name || '—'}</span>}
              </label>
            ))}
          </div>
          {form.role === 'super_admin' && <span className="hint" style={{ margin: 0 }}>Um super administrador vê sempre todos os condomínios; aqui indicas apenas de quais é o administrador responsável.</span>}
        </div>
      )}
      {form.role === 'owner' && !isNew && user.condominiums.length > 0 && (
        <div className="msg warn">Ao passar a condómino, deixa de administrar {user.condominiums.map((c) => c.name).join(', ')}.</div>
      )}
      {form.role === 'owner' && isNew && (
        <p className="hint" style={{ margin: 0 }}>Para associar este condómino a uma fração, usa depois a página Condóminos do condomínio.</p>
      )}

      {!isNew && !isSelf && (
        <label className="remember" style={{ margin: 0 }}>
          <input type="checkbox" checked={form.is_active} onChange={set('is_active')} />
          Conta ativa (desativada, a pessoa não consegue usar a aplicação, mas a ficha mantém-se)
        </label>
      )}

      {isNew && (
        <div className="field">
          <label>Acesso à aplicação</label>
          <div className="billing-choice">
            <label className="remember" style={{ margin: 0 }}><input type="radio" name="pu-access" checked={access === 'password'} onChange={() => setAccess('password')} /> Definir já a palavra-passe</label>
            {access === 'password' && (
              <div className="row" style={{ gap: '.4rem', flexWrap: 'nowrap', marginLeft: '1.6rem' }}>
                <div className="password-wrap" style={{ flex: 1 }}>
                  <input type={showPw ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)} minLength={8} maxLength={72}
                    autoComplete="new-password" aria-label="Palavra-passe" placeholder="Pelo menos 8 caracteres, com letras e números" />
                  <button type="button" className="password-toggle" onClick={() => setShowPw((v) => !v)}>{showPw ? 'Ocultar' : 'Mostrar'}</button>
                </div>
                <button type="button" className="btn secondary small" onClick={() => { setPassword(generatePassword()); setShowPw(true) }}>Gerar</button>
              </div>
            )}
            <label className="remember" style={{ margin: 0 }}><input type="radio" name="pu-access" checked={access === 'invite'} onChange={() => setAccess('invite')} /> Enviar convite por email (a pessoa escolhe a palavra-passe)</label>
            <label className="remember" style={{ margin: 0 }}><input type="radio" name="pu-access" checked={access === 'none'} onChange={() => setAccess('none')} /> Sem acesso por agora</label>
          </div>
        </div>
      )}

      <div className="modal-actions">
        <button type="button" className="btn secondary small" onClick={onCancel}>Cancelar</button>
        <button className="btn small" disabled={busy}>{busy ? 'A guardar…' : isNew ? 'Criar utilizador' : 'Guardar'}</button>
      </div>
    </form>
  )
}

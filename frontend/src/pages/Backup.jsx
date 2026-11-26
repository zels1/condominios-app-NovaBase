import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useCondo } from '../lib/CondoContext'

// Cópia de segurança: descarrega um ZIP com todos os dados (e, se quiser, os ficheiros).
// Em browsers que o permitem (Chrome, Edge), o administrador escolhe a pasta e o nome.
const canChoose = typeof window !== 'undefined' && 'showSaveFilePicker' in window

const TABLE_LABELS = {
  users: 'Fichas de pessoas', platform_settings: 'Definições da plataforma', condominiums: 'Condomínios',
  fractions: 'Frações', fraction_owners: 'Ligações condómino–fração', budgets: 'Orçamentos',
  quotas: 'Quotas e faturas', charge_types: 'Rubricas', fraction_charges: 'Rubricas por fração',
  quota_lines: 'Linhas das quotas', payments: 'Pagamentos', late_fee_configs: 'Juros de mora',
  reminder_configs: 'Lembretes (configuração)', reminder_logs: 'Lembretes enviados', suppliers: 'Fornecedores',
  contracts: 'Contratos', expenses: 'Despesas', occurrences: 'Ocorrências', occurrence_updates: 'Histórico de ocorrências',
  maintenance_tasks: 'Manutenção', maintenance_logs: 'Registos de manutenção', assemblies: 'Assembleias',
  agenda_items: 'Pontos da ordem de trabalhos', proxies: 'Procurações', attendances: 'Presenças', votes: 'Votos',
  documents: 'Documentos', communications: 'Comunicações', audit_logs: 'Histórico de ações',
}
const label = (t) => TABLE_LABELS[t] || t

function stamp() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`
}

export default function Backup() {
  const { me, condominiums, isAdmin } = useCondo()
  const [includeFiles, setIncludeFiles] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const superAdmin = me?.role === 'super_admin'

  async function run() {
    setMsg(null)
    const suggested = `domvus-copia-${stamp()}.zip`
    let handle = null
    if (canChoose) {
      // tem de ser pedido logo no clique, antes de preparar a cópia
      try {
        handle = await window.showSaveFilePicker({
          suggestedName: suggested,
          types: [{ description: 'Cópia de segurança (ZIP)', accept: { 'application/zip': ['.zip'] } }],
        })
      } catch (e) {
        if (e?.name === 'AbortError') return // cancelou a escolha
        handle = null
      }
    }
    setBusy(true)
    try {
      const { blob, filename } = await api.fetchFile(`/backup?include_files=${includeFiles}`, suggested)
      if (handle) {
        const w = await handle.createWritable()
        await w.write(blob)
        await w.close()
        setMsg({ type: 'success', text: `Cópia de segurança guardada como "${handle.name}" (${(blob.size / 1048576).toLocaleString('pt-PT', { maximumFractionDigits: 1 })} MB).` })
      } else {
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url; a.download = filename
        document.body.appendChild(a); a.click(); a.remove()
        setTimeout(() => URL.revokeObjectURL(url), 10000)
        setMsg({ type: 'success', text: `Cópia de segurança descarregada: ${filename}. Está na pasta de transferências do browser.` })
      }
    } catch (e) {
      setMsg({ type: 'error', text: `Não foi possível criar a cópia: ${e.message}` })
    }
    setBusy(false)
  }

  if (!isAdmin) return <div className="empty">Só o administrador pode criar cópias de segurança.</div>

  return (
    <div className="stack">
      <div className="page-header">
        <div>
          <h1>Cópia de segurança</h1>
          <p className="subtitle">Descarrega uma cópia dos dados para guardar onde quiseres.</p>
        </div>
      </div>

      <div className="card stack">
        <p style={{ margin: 0 }}>
          A cópia inclui {superAdmin
            ? <strong>todos os dados da plataforma</strong>
            : <>os dados dos <strong>{condominiums.length} condomínio(s) que geres</strong> ({condominiums.map((c) => c.name).join(', ')})</>}:
          frações, condóminos, quotas, pagamentos, despesas, fornecedores, manutenção, ocorrências, assembleias, documentos, etc.
        </p>
        <p className="hint" style={{ margin: 0 }}>
          É um ficheiro ZIP com uma tabela por ficheiro, em JSON (para restaurar ou migrar) e em CSV (abre no Excel).
          As palavras-passe não são incluídas — continuam guardadas no Supabase.
        </p>
        <label className="remember" style={{ margin: 0 }}>
          <input type="checkbox" checked={includeFiles} onChange={(e) => setIncludeFiles(e.target.checked)} />
          Incluir também os ficheiros carregados (fotos, documentos, apólices, contratos) — demora mais e o ZIP fica maior
        </label>
        <div className="row" style={{ gap: '.6rem', alignItems: 'center' }}>
          <button className="btn" disabled={busy} onClick={run}>
            {busy ? 'A preparar a cópia…' : canChoose ? '⬇ Escolher onde guardar e criar cópia' : '⬇ Descarregar cópia de segurança'}
          </button>
          {!canChoose && <span className="hint">Neste browser o ficheiro vai para a pasta de transferências (no Chrome ou Edge podes escolher a pasta).</span>}
        </div>
        {msg && <div className={`msg ${msg.type}`}>{msg.text}</div>}
        <p className="hint" style={{ margin: 0 }}>
          ⚠ A cópia contém dados pessoais dos condóminos (RGPD): guarda-a num local seguro e privado, por exemplo um disco encriptado ou uma pasta com acesso restrito.
        </p>
      </div>

      <RestoreCard />
    </div>
  )
}

// ---------- Restaurar: junta só o que falta (nunca apaga nem altera o que existe) ----------
function RestoreCard() {
  const [allowed, setAllowed] = useState(null)
  const [file, setFile] = useState(null)
  const [analysis, setAnalysis] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(null) // 'analyse' | 'apply'
  const [err, setErr] = useState(null)
  const input = useRef(null)

  useEffect(() => { api.get('/backup/restore/can').then((r) => setAllowed(r.can_restore)).catch(() => setAllowed(false)) }, [])
  if (!allowed) return null

  function pick(e) {
    setFile(e.target.files?.[0] || null)
    setAnalysis(null); setResult(null); setErr(null)
  }

  async function analyse() {
    setErr(null); setResult(null); setBusy('analyse')
    try { setAnalysis(await api.upload('/backup/restore?apply=false', file, 'application/zip')) } catch (e) { setErr(e.message) }
    setBusy(null)
  }

  async function apply() {
    if (!window.confirm(`Repor ${analysis.total_missing} registo(s) em falta a partir desta cópia? Nada do que existe agora é apagado ou alterado.`)) return
    setErr(null); setBusy('apply')
    try {
      setResult(await api.upload('/backup/restore?apply=true', file, 'application/zip'))
      setAnalysis(null)
    } catch (e) { setErr(e.message) }
    setBusy(null)
  }

  const created = analysis?.criada_em ? new Date(analysis.criada_em).toLocaleString('pt-PT', { dateStyle: 'short', timeStyle: 'short' }) : null
  const missingTables = (analysis?.tables || []).filter((t) => t.missing > 0)

  return (
    <div className="card stack">
      <div>
        <h2 style={{ margin: 0 }}>Restaurar cópia</h2>
        <p className="hint" style={{ margin: '.2rem 0 0' }}>
          Repõe a partir de uma cópia o que foi apagado: só junta os registos e ficheiros que faltam.
          Nada do que existe agora é apagado ou alterado — alterações feitas depois da cópia mantêm-se.
        </p>
      </div>

      <div className="row" style={{ gap: '.6rem', alignItems: 'center' }}>
        <input ref={input} type="file" accept=".zip,application/zip" onChange={pick} style={{ display: 'none' }} />
        <button type="button" className="btn secondary" onClick={() => input.current?.click()} disabled={!!busy}>Escolher ficheiro ZIP…</button>
        <span className="hint" style={{ margin: 0, overflowWrap: 'anywhere' }}>{file ? `${file.name} (${file.size < 1048576 ? `${Math.max(1, Math.round(file.size / 1024))} KB` : `${(file.size / 1048576).toLocaleString('pt-PT', { maximumFractionDigits: 1 })} MB`})` : 'Nenhum ficheiro escolhido'}</span>
        {file && !analysis && !result && (
          <button className="btn" onClick={analyse} disabled={!!busy}>{busy === 'analyse' ? 'A analisar…' : 'Analisar cópia'}</button>
        )}
      </div>

      {err && <div className="msg error">{err}</div>}

      {analysis && (
        <div className="stack">
          <p style={{ margin: 0 }}>
            Cópia criada {created ? `em ${created}` : ''}{analysis.criada_por ? ` por ${analysis.criada_por}` : ''}{analysis.ambito ? ` (${analysis.ambito})` : ''}.
          </p>
          {analysis.total_missing === 0 ? (
            <div className="msg success">Não falta nada: todos os registos desta cópia já existem.{analysis.files_in_backup > 0 ? ' Os ficheiros em falta, se houver, também podem ser repostos.' : ''}</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>O que falta</th><th style={{ textAlign: 'right' }}>Na cópia</th><th style={{ textAlign: 'right' }}>Em falta</th></tr></thead>
                <tbody>
                  {missingTables.map((t) => (
                    <tr key={t.table}><td>{label(t.table)}</td><td className="num">{t.in_backup}</td><td className="num"><strong>{t.missing}</strong></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="hint" style={{ margin: 0 }}>
            {analysis.files_in_backup > 0
              ? `A cópia traz ${analysis.files_in_backup} ficheiro(s): os que já não estiverem guardados são repostos.`
              : 'Esta cópia não inclui ficheiros (fotos, documentos): só os dados são repostos.'}
            {' '}Antes de restaurar, é guardada automaticamente uma cópia do estado atual.
          </p>
          {(analysis.total_missing > 0 || analysis.files_in_backup > 0) && (
            <div className="row" style={{ gap: '.5rem' }}>
              <button className="btn" onClick={apply} disabled={!!busy}>{busy === 'apply' ? 'A restaurar…' : analysis.total_missing > 0 ? `Restaurar ${analysis.total_missing} registo(s) em falta` : 'Repor ficheiros em falta'}</button>
              <button className="btn secondary" onClick={() => setAnalysis(null)} disabled={!!busy}>Cancelar</button>
            </div>
          )}
        </div>
      )}

      {result && (
        <div className="stack">
          <div className="msg success">
            Restauro concluído: {result.total_inserted} registo(s) reposto(s)
            {result.files.restored > 0 && `, ${result.files.restored} ficheiro(s) reposto(s)`}.
            {result.snapshot && <> O estado anterior ficou guardado no Supabase Storage em <code>{result.snapshot}</code>.</>}
          </div>
          {result.total_inserted > 0 && (
            <p className="hint" style={{ margin: 0 }}>{Object.entries(result.inserted).map(([t, n]) => `${label(t)}: ${n}`).join(' · ')}</p>
          )}
          {result.total_skipped > 0 && (
            <div className="msg warn">
              {result.total_skipped} registo(s) não foram repostos porque entram em conflito com dados atuais
              (por exemplo, um email que entretanto passou a pertencer a outra ficha, ou um registo que depende de outro que não foi reposto).
              {result.skip_reasons?.length > 0 && <details style={{ marginTop: '.3rem' }}><summary>Ver detalhes</summary><ul style={{ margin: '.3rem 0 0' }}>{result.skip_reasons.map((r, i) => <li key={i} style={{ fontSize: '.82rem' }}>{r}</li>)}</ul></details>}
            </div>
          )}
          {result.files.failed.length > 0 && (
            <div className="msg error">{result.files.failed.length} ficheiro(s) não foram repostos: {result.files.failed.slice(0, 5).join('; ')}</div>
          )}
          <div><button className="btn secondary small" onClick={() => { setResult(null); setFile(null); if (input.current) input.current.value = '' }}>Restaurar outra cópia</button></div>
        </div>
      )}
    </div>
  )
}

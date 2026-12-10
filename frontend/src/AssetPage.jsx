import { useContext, useEffect, useState } from 'react'
import { AssetForm } from './AssetForm.jsx'
import { api, day, Dialog, label, Loading, Me, Pill, Problem, useApi, useCan, useTask, when } from './lib.jsx'

const ACTIONS = ['sync', 'reboot', 'lock', 'retire', 'wipe']
const EFFECT = {
  sync: 'Asks the device to check in with Intune now.',
  reboot: 'Restarts the device. Unsaved work will be lost.',
  lock: 'Locks the device. Not supported on every platform.',
  retire: 'Removes company data and takes the device out of Intune. Another administrator has to approve it.',
  wipe: 'Erases everything on the device and resets it. This cannot be undone. Another administrator has to approve it.',
}

export function AssetPage({ id }) {
  const canEdit = useCan('technician')
  const me = useContext(Me)
  const page = useApi(`assets/${id}/`)
  const history = useApi(`assets/${id}/history/`)
  const task = useTask()
  const [open, setOpen] = useState(null)
  const [notice, setNotice] = useState(null)
  const a = page.data
  if (!a || page.stale) return <Loading error={page.error} retry={page.reload} />

  const refresh = async () => { await Promise.all([page.reload(), history.reload()]) }
  const post = (path, body) => task.run(async () => { await api(`assets/${id}/${path}/`, 'POST', body ?? {}); await refresh() })
  const done = async message => { setOpen(null); setNotice(message); await refresh() }
  const t = a.intune

  return (
    <>
      <p><a href="#/assets">Assets</a></p>
      <header className="page">
        <div><h1>{a.name}</h1><p className="row"><span className="code">{a.tag}</span><Pill value={a.status} /></p></div>
        <div className="row">
          <a className="button" href={'#/labels?' + new URLSearchParams({ tag: a.tag, serial: a.serial_number || '', model: a.model })}>Print label</a>
          {canEdit && <>
            <button onClick={() => setOpen('edit')}>Edit</button>
            {a.moves.length > 0 && (
              <select aria-label="Change status" value="" disabled={task.busy} onChange={e => post('move', { status: e.target.value })}>
                <option value="" disabled>Change status…</option>
                {a.moves.map(m => <option key={m} value={m}>{label(m)}</option>)}
              </select>
            )}
            {a.status === 'in_stock' && <button className="primary" onClick={() => setOpen('checkout')}>Check out</button>}
            {a.status === 'assigned' && <button className="primary" disabled={task.busy} onClick={() => post('check-in')}>Check in</button>}
          </>}
        </div>
      </header>
      <Problem>{task.error || page.error}</Problem>
      {notice && <p className="notice" role="status">{notice}</p>}

      <div className="columns">
        <section>
          <h2>Our record</h2>
          <Facts rows={[
            ['Assigned to', a.assigned_to && <>{a.assigned_to.display_name}{!a.assigned_to.account_enabled && <> <span className="pill bad">Account disabled</span></>}</>],
            ['Location', a.location?.name], ['Type', label(a.kind)], ['Manufacturer', a.manufacturer], ['Model', a.model],
            ['Serial number', a.serial_number && <span className="code">{a.serial_number}</span>], ['Purchased', day(a.purchase_date)],
            ['Warranty ends', day(a.warranty_end)], ['Cost', a.cost && Number(a.cost).toLocaleString([], { minimumFractionDigits: 2 })], ['PO number', a.po_number], ['Notes', a.notes],
          ]} />
        </section>
        {t && (
          <section>
            <h2>Reported by Intune</h2>
            {!t.present && <Problem>Intune stopped reporting this device on {when(t.missing_since)}.</Problem>}
            {t.primary_user && a.assigned_to && t.primary_user !== a.assigned_to.display_name &&
              <p className="notice warn">Intune says {t.primary_user} uses this device.</p>}
            <Facts rows={[
              ['Compliance', <Pill value={t.compliance} />], ['Last check-in', when(t.last_sync_at)], ['Primary user', t.primary_user],
              ['Device name', t.device_name], ['System', [t.os_name, t.os_version].join(' ')],
              ['Encrypted', t.is_encrypted === null ? 'Unknown' : t.is_encrypted ? 'Yes' : 'No'],
              ['Storage free', t.storage_total ? `${gb(t.storage_free)} of ${gb(t.storage_total)} GB` : null], ['Enrolled', t.enrolled_at && when(t.enrolled_at)],
            ]} />
            {canEdit && me.device_actions && t.present && (
              <div className="row">{ACTIONS.map(x => <button key={x} className={x === 'wipe' || x === 'retire' ? 'danger' : ''} onClick={() => setOpen(x)}>{label(x)}</button>)}</div>
            )}
          </section>
        )}
        {a.azure && (
          <section>
            <h2>Reported by Azure</h2>
            {!a.azure.present && <Problem>Azure stopped reporting this on {when(a.azure.missing_since)}.</Problem>}
            <Facts rows={[['Resource type', a.azure.resource_type], ['Resource group', a.azure.resource_group], ['Region', a.azure.region], ['Size', a.azure.sku],
              ['Subscription', <span className="code">{a.azure.subscription_id}</span>], ['Tags', Object.entries(a.azure.tags).map(([k, v]) => `${k}: ${v}`).join(', ')]]} />
          </section>
        )}
        <section>
          <h2>History</h2>
          {!history.data ? <Loading error={history.error} retry={history.reload} /> : (
            <ol className="history">{history.data.map(e => (
              <li key={e.id}><strong>{label(e.action)}</strong> <span className="quiet">{e.actor}, {when(e.at)}</span><Changes of={e.changes} /></li>
            ))}</ol>
          )}
        </section>
      </div>

      {open === 'edit' && <Dialog title="Edit asset" onClose={() => setOpen(null)}><AssetForm asset={a} onSaved={() => done('Asset saved.')} /></Dialog>}
      {open === 'checkout' && <Dialog title={'Check out ' + a.name} onClose={() => setOpen(null)}><CheckOut id={id} onDone={p => done(`Checked out to ${p.display_name}.`)} /></Dialog>}
      {ACTIONS.includes(open) && <Dialog title={`${label(open)} ${t.device_name}`} onClose={() => setOpen(null)}><DeviceAction asset={a} action={open} onDone={done} /></Dialog>}
    </>
  )
}

const gb = bytes => Math.round((bytes ?? 0) / 1e9)
const Facts = ({ rows }) => <dl>{rows.filter(r => r[1]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>

function Changes({ of }) {
  const show = v => (v === null || v === '' ? 'none' : String(v))
  const lines = Object.entries(of).filter(([, v]) => v)
  if (!lines.length) return null
  return <small>{lines.map(([k, v]) => <span key={k}>{label(k)}: {Array.isArray(v) ? `${show(v[0])} → ${show(v[1])}` : show(v)}</span>)}</small>
}

function CheckOut({ id, onDone }) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  useEffect(() => { const timer = setTimeout(() => setQ(text), 250); return () => clearTimeout(timer) }, [text])
  const people = useApi('people/?q=' + encodeURIComponent(q))
  const task = useTask()
  return (
    <>
      <label>Person<input type="search" autoFocus placeholder="Name or email" value={text} onChange={e => setText(e.target.value)} /></label>
      <Problem>{task.error || people.error}</Problem>
      <ul className="picker">
        {people.data?.results.slice(0, 8).map(p => (
          <li key={p.id}><button disabled={task.busy} onClick={() => task.run(async () => { await api(`assets/${id}/check-out/`, 'POST', { person: p.id }); await onDone(p) })}>
            {p.display_name}<small>{[p.department, p.email].filter(Boolean).join(', ')}</small></button></li>
        ))}
      </ul>
      {people.data?.count === 0 && <p className="quiet">No one found. People come from Entra when a sync runs.</p>}
    </>
  )
}

function DeviceAction({ asset, action, onDone }) {
  const serious = action === 'retire' || action === 'wipe'
  const [reason, setReason] = useState('')
  const [confirm, setConfirm] = useState('')
  const task = useTask()
  const submit = e => {
    e.preventDefault()
    task.run(async () => {
      await api('device-actions/', 'POST', { asset: asset.id, action, reason, confirm })
      await onDone(serious ? 'Request sent for approval.' : `${label(action)} queued.`)
    })
  }
  return (
    <form onSubmit={submit}>
      <p>{EFFECT[action]}</p>
      {serious && <>
        <label>Reason<input required maxLength="500" value={reason} onChange={e => setReason(e.target.value)} /></label>
        <label>Type {asset.intune.device_name} to confirm<input required autoComplete="off" value={confirm} onChange={e => setConfirm(e.target.value)} /></label>
      </>}
      <Problem>{task.error}</Problem>
      <div className="row end"><button className={serious ? 'danger solid' : 'primary'} disabled={task.busy || (serious && confirm !== asset.intune.device_name)}>
        {serious ? `Request ${action}` : label(action)}</button></div>
    </form>
  )
}

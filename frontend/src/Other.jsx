import { useEffect, useState } from 'react'
import { api, label, Loading, Pager, Pill, Problem, STATUSES, useApi, useCan, useTask, when } from './lib.jsx'

export function Overview() {
  const { data: d, error, reload } = useApi('dashboard/')
  if (!d) return <Loading error={error} retry={reload} />
  const flagged = d.attention.filter(x => x.count > 0)
  const clear = d.attention.filter(x => x.count === 0)
  return (
    <>
      <header className="page"><h1>Overview</h1></header>
      {(d.pending_actions > 0 || d.open_conflicts > 0) && (
        <p className="notice warn">
          {d.pending_actions > 0 && <a href="#/approvals">{d.pending_actions} device {d.pending_actions === 1 ? 'action' : 'actions'} waiting for approval</a>}
          {d.pending_actions > 0 && d.open_conflicts > 0 && ' and '}
          {d.open_conflicts > 0 && <a href="#/sync">{d.open_conflicts} sync {d.open_conflicts === 1 ? 'conflict' : 'conflicts'} to review</a>}
        </p>
      )}
      <div className="columns">
        <section className="wide">
          <h2>Needs attention</h2>
          {flagged.length === 0 ? <p className="quiet">Nothing needs attention.</p> : (
            <ul className="attention">{flagged.map(x => <li key={x.key}><a href={'#/assets?attention=' + x.key}><b>{x.count}</b>{x.label}</a></li>)}</ul>
          )}
          {clear.length > 0 && flagged.length > 0 && <p className="quiet">All clear: {clear.map(x => x.label.toLowerCase().replace('intune', 'Intune').replace('azure', 'Azure')).join('; ')}.</p>}
        </section>
        <section><h2>{d.total} assets by status</h2><Bars counts={d.status} order={STATUSES} link={k => '#/assets?status=' + k} /></section>
        <section><h2>Intune compliance</h2>{Object.keys(d.compliance).length ? <Bars counts={d.compliance} /> : <p className="quiet">No Intune devices yet.</p>}</section>
        <section>
          <h2>Last sync</h2>
          <dl>{Object.entries(d.last_sync).map(([k, run]) => <div key={k}><dt>{label(k)}</dt><dd>{run ? <>{when(run.started_at)} <Pill value={run.status} /></> : <span className="quiet">Never</span>}</dd></div>)}</dl>
        </section>
      </div>
    </>
  )
}

function Bars({ counts, order, link }) {
  const keys = order ? order.filter(k => counts[k]) : Object.keys(counts).sort((a, b) => counts[b] - counts[a])
  const top = Math.max(1, ...Object.values(counts))
  return (
    <ul className="bars">{keys.map(k => (
      <li key={k}>{link ? <a href={link(k)}>{label(k)}</a> : <span>{label(k)}</span>}
        <i><i style={{ width: `${(counts[k] / top) * 100}%` }} /></i><b>{counts[k]}</b></li>
    ))}</ul>
  )
}

export function Sync() {
  const canEdit = useCan('technician')
  const runs = useApi('sync-runs/')
  const conflicts = useApi('conflicts/')
  const task = useTask()
  const [queued, setQueued] = useState(null)
  useEffect(() => {
    const timer = setInterval(() => { runs.reload(); conflicts.reload() }, 5000)
    return () => clearInterval(timer)
  }, [runs.reload, conflicts.reload])
  const start = source => task.run(async () => { await api('sync-runs/', 'POST', { source }); setQueued(source); await runs.reload() })
  const resolve = id => task.run(async () => { await api(`conflicts/${id}/resolve/`, 'POST', {}); await conflicts.reload() })
  return (
    <>
      <header className="page">
        <h1>Sync</h1>
        {canEdit && <div className="row">{['people', 'intune', 'azure'].map(x => <button key={x} disabled={task.busy} onClick={() => start(x)}>Sync {label(x)}</button>)}</div>}
      </header>
      <Problem>{task.error}</Problem>
      {queued && <p className="notice" role="status">{label(queued)} sync queued. It will appear below when it starts.</p>}
      {conflicts.data?.count > 0 && (
        <section>
          <h2>Conflicts to review</h2>
          <ul className="cards">{conflicts.data.results.map(c => (
            <li key={c.id}><p>{c.message}</p><div className="row">{c.asset && <a href={'#/assets/' + c.asset}>View asset</a>}
              {canEdit && <button disabled={task.busy} onClick={() => resolve(c.id)}>Mark resolved</button>}</div></li>
          ))}</ul>
        </section>
      )}
      <h2>Recent runs</h2>
      {!runs.data ? <Loading error={runs.error} retry={runs.reload} /> : runs.data.count === 0 ? <p className="empty">No syncs have run yet.</p> : (
        <table>
          <thead><tr><th>Source</th><th>Started</th><th>Result</th><th>Changes</th></tr></thead>
          <tbody>{runs.data.results.map(r => (
            <tr key={r.id}><td>{label(r.source)}</td><td data-label="Started">{when(r.started_at)}</td><td data-label="Result"><Pill value={r.status} /></td>
              <td data-label="Changes">{Object.entries(r.counts).filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(', ') || <span className="quiet">None</span>}{r.message && <small>{r.message}</small>}</td></tr>
          ))}</tbody>
        </table>
      )}
    </>
  )
}

export function Approvals() {
  const isAdmin = useCan('admin')
  const [page, setPage] = useState(1)
  const list = useApi('device-actions/?page=' + page)
  const task = useTask()
  const decide = (id, verb) => task.run(async () => { await api(`device-actions/${id}/${verb}/`, 'POST', {}); await list.reload() })
  return (
    <>
      <header className="page"><h1>Device actions</h1></header>
      <Problem>{task.error}</Problem>
      {!list.data ? <Loading error={list.error} retry={list.reload} /> : list.data.count === 0 ? <p className="empty">No device actions yet. Start one from an Intune device's page.</p> : (
        <>
          <table>
            <thead><tr><th>Device</th><th>Action</th><th>Requested</th><th>Status</th><th></th></tr></thead>
            <tbody>{list.data.results.map(r => (
              <tr key={r.id}><td><a href={'#/assets/' + r.asset}>{r.asset_name}</a></td><td data-label="Action">{label(r.action)}{r.reason && <small>{r.reason}</small>}</td>
                <td data-label="Requested">{r.requested_by}<small>{when(r.created_at)}</small></td>
                <td data-label="Status"><Pill value={r.status} />{r.message && <small>{r.message}</small>}</td>
                <td>{isAdmin && r.status === 'pending' && <div className="row">
                  {r.can_approve && <button className="danger solid" disabled={task.busy} onClick={() => decide(r.id, 'approve')}>Approve {r.action}</button>}
                  <button disabled={task.busy} onClick={() => decide(r.id, 'reject')}>Reject</button></div>}</td></tr>
            ))}</tbody>
          </table>
          <Pager data={list.data} page={page} onPage={setPage} />
        </>
      )}
    </>
  )
}

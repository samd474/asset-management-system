import { useEffect, useRef, useState } from 'react'
import { AssetForm } from './AssetForm.jsx'
import { Dialog, go, KINDS, label, Loading, Pager, Pill, Problem, STATUSES, useApi, useCan } from './lib.jsx'

export function Assets({ query }) {
  const canEdit = useCan('technician')
  const [adding, setAdding] = useState(false)
  const [text, setText] = useState(query.get('q') || '')
  const page = Number(query.get('page')) || 1

  const timer = useRef(null)

  const change = (name, value) => {
    // Read the address bar, not props: a delayed search must not undo a newer filter.
    const next = new URLSearchParams(window.location.hash.split('?')[1])
    value ? next.set(name, value) : next.delete(name)
    if (name !== 'page') next.delete('page')
    go('/assets?' + next)
  }
  const search = value => {
    setText(value)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => change('q', value), 300)
  }
  const clear = () => {
    clearTimeout(timer.current)
    setText('')
    go('/assets')
  }
  const q = query.get('q') || ''
  useEffect(() => { setText(q) }, [q])
  useEffect(() => () => clearTimeout(timer.current), [])

  const list = useApi('assets/?' + query)
  const filtered = [...query.keys()].some(k => k !== 'page')
  const exportQuery = new URLSearchParams(query)
  exportQuery.delete('page')

  return (
    <>
      <header className="page">
        <h1>Assets</h1>
        <div className="row">
          <a className="button" href={'/api/assets/export/?' + exportQuery}>Export CSV</a>
          {canEdit && <button className="primary" onClick={() => setAdding(true)}>Add asset</button>}
        </div>
      </header>
      <div className="filters">
        <input type="search" aria-label="Search assets" placeholder="Name, tag, serial, model or person" value={text} onChange={e => search(e.target.value)} />
        <Choose name="status" options={STATUSES} {...{ query, change }} />
        <Choose name="kind" options={KINDS} {...{ query, change }} />
        <Choose name="source" options={['manual', 'intune', 'azure']} {...{ query, change }} />
        {filtered && <button className="plain" onClick={clear}>Clear filters</button>}
      </div>
      {query.get('attention') && <p className="quiet">Showing assets flagged on the overview.</p>}
      {!list.data ? <Loading error={list.error} retry={list.reload} /> : list.data.count === 0 ? (
        <p className="empty">{filtered ? 'No assets match these filters.' : 'No assets yet. Add one, or run a sync to bring devices in from Intune.'}</p>
      ) : (
        <div className={list.stale ? 'fading' : ''}>
          <Problem>{list.error}</Problem>
          <table>
            <thead><tr><th>Asset</th><th>Type</th><th>Status</th><th>Assigned to</th><th>Serial</th><th>Intune</th></tr></thead>
            <tbody>
              {list.data.results.map(a => (
                <tr key={a.id}>
                  <td><a href={'#/assets/' + a.id}>{a.name}</a><small>{a.tag}</small></td>
                  <td data-label="Type">{label(a.kind)}<small>{[a.manufacturer, a.model].filter(Boolean).join(' ')}</small></td>
                  <td data-label="Status"><Pill value={a.status} /></td>
                  <td data-label="Assigned to">{a.assigned_to || <span className="quiet">–</span>}</td>
                  <td data-label="Serial" className="code">{a.serial_number || <span className="quiet">–</span>}</td>
                  <td data-label="Intune">{a.compliance ? <Pill value={a.compliance} /> : <span className="quiet">–</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager data={list.data} page={page} onPage={n => change('page', String(n))} />
        </div>
      )}
      {adding && (
        <Dialog title="Add asset" onClose={() => setAdding(false)}>
          <AssetForm onSaved={a => go('/assets/' + a.id)} />
        </Dialog>
      )}
    </>
  )
}

function Choose({ name, options, query, change }) {
  return (
    <select aria-label={'Filter by ' + name} value={query.get(name) || ''} onChange={e => change(name, e.target.value)}>
      <option value="">{name === 'kind' ? 'Any type' : 'Any ' + name}</option>
      {options.map(o => <option key={o} value={o}>{label(o)}</option>)}
    </select>
  )
}

import { useState } from 'react'
import { api, KINDS, label, Problem, useApi, useTask } from './lib.jsx'

const NEW_PLACE = 'new'

export function AssetForm({ asset, onSaved }) {
  const places = useApi('locations/')
  const task = useTask()
  const [place, setPlace] = useState(asset?.location?.id ? String(asset.location.id) : '')

  const save = event => {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
    task.run(async () => {
      const { new_place, ...body } = values
      for (const key of ['purchase_date', 'warranty_end', 'cost']) body[key] = body[key] || null
      if (place === NEW_PLACE) {
        const made = await api('locations/', 'POST', { name: new_place })
        await places.reload()
        setPlace(String(made.id)) // so that retrying after a later error doesn't create it twice
        body.location = made.id
      } else body.location = place ? Number(place) : null
      onSaved(asset
        ? await api(`assets/${asset.id}/`, 'PATCH', { ...body, version: asset.version })
        : await api('assets/', 'POST', body))
    })
  }
  const field = (name, title, props) => (
    <label>{title}<input name={name} defaultValue={asset?.[name] ?? ''} {...props} /></label>
  )
  return (
    <form onSubmit={save}>
      <div className="grid">
        {field('name', 'Name', { required: true, maxLength: 255 })}
        {field('tag', 'Asset tag', { maxLength: 64, required: !!asset, placeholder: asset ? '' : 'Leave blank for automatic' })}
        <label>Type<select name="kind" defaultValue={asset?.kind || 'laptop'}>{KINDS.map(k => <option key={k} value={k}>{label(k)}</option>)}</select></label>
        {!asset && <label>Status<select name="status" defaultValue="in_stock">{['ordered', 'in_stock', 'active'].map(k => <option key={k} value={k}>{label(k)}</option>)}</select></label>}
        {field('serial_number', 'Serial number', { maxLength: 128 })}
        {field('manufacturer', 'Manufacturer', { maxLength: 128 })}
        {field('model', 'Model', { maxLength: 128 })}
        <label>Location
          <select value={place} onChange={e => setPlace(e.target.value)} disabled={!places.data}>
            <option value="">None</option>
            {places.data?.map(l => <option key={l.id} value={l.id}>{l.name}</option>)}
            <option value={NEW_PLACE}>New location…</option>
          </select>
        </label>
        {place === NEW_PLACE && <label>New location name<input name="new_place" required maxLength="128" /></label>}
        {field('purchase_date', 'Purchased', { type: 'date' })}
        {field('warranty_end', 'Warranty ends', { type: 'date' })}
        {field('cost', 'Cost', { type: 'number', step: '0.01', min: 0 })}
        {field('po_number', 'PO number', { maxLength: 64 })}
      </div>
      <label>Notes<textarea name="notes" rows="3" defaultValue={asset?.notes} /></label>
      <Problem>{places.error || task.error}</Problem>
      <div className="row end"><button className="primary" disabled={task.busy || !places.data}>{task.busy ? 'Saving…' : 'Save asset'}</button></div>
    </form>
  )
}

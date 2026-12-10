import { useState } from 'react'
import { MAX_LENGTH, QUIET, size, svg, unsupported, widths } from './barcode.js'

const FIELDS = [
  ['tag', 'Asset tag'],
  ['serial', 'Serial number'],
  ['model', 'Model number'],
]

/** Make Code 128 labels from typed-in values, or from an asset via #/labels?tag=…&serial=…&model=… */
export function Labels({ query }) {
  const [values, setValues] = useState(() => Object.fromEntries(FIELDS.map(([k]) => [k, query.get(k) || ''])))
  const [copies, setCopies] = useState(1)
  const [captions, setCaptions] = useState(true)

  const codes = FIELDS.map(([key, title]) => {
    const text = values[key].trim()
    const bad = unsupported(text)
    let problem = null
    if (bad.length) problem = `Barcodes can't hold ${bad.map(c => (c.trim() ? `“${c}”` : 'tabs or line breaks')).join(', ')}. Use plain letters, digits and symbols.`
    else if (text.length > MAX_LENGTH) problem = `Too long for a label (${text.length} characters; the limit is ${MAX_LENGTH}).`
    return { key, title, text, problem }
  })
  const ready = codes.filter(c => c.text && !c.problem)
  const blocked = codes.some(c => c.problem)
  const count = Math.min(50, Math.max(1, Number(copies) || 1))

  return (
    <>
      <header className="page noprint">
        <h1>Labels</h1>
        <button className="primary" disabled={!ready.length || blocked} onClick={() => window.print()}>
          Print {count > 1 ? `${count} labels` : 'label'}
        </button>
      </header>
      <section className="noprint">
        <p className="quiet">Each value becomes a Code 128 barcode, which any handheld scanner can read. Leave a field blank to leave it off the label.</p>
        <div className="grid">
          {FIELDS.map(([key, title]) => (
            <label key={key}>{title}
              <input value={values[key]} autoComplete="off" spellCheck="false" maxLength={MAX_LENGTH * 2}
                onChange={e => setValues({ ...values, [key]: e.target.value })} />
            </label>
          ))}
          <label>Copies<input type="number" min="1" max="50" value={copies} onChange={e => setCopies(e.target.value)} /></label>
        </div>
        <label className="check"><input type="checkbox" checked={captions} onChange={e => setCaptions(e.target.checked)} /> Show field names on the label</label>
        {codes.filter(c => c.problem).map(c => <p key={c.key} className="problem" role="alert">{c.title}: {c.problem}</p>)}
      </section>

      {ready.length === 0 ? <p className="empty noprint">Type a value above to see its barcode.</p> : (
        <div className="sheet">
          {Array.from({ length: count }, (_, n) => (
            <div className="label" key={n} aria-hidden={n > 0 || undefined}>
              {ready.map(c => (
                <figure key={c.key}>
                  {captions && <figcaption>{c.title}</figcaption>}
                  <Barcode text={c.text} />
                  <div className="human">{c.text}</div>
                  {n === 0 && <button className="plain noprint" onClick={() => download(c)}>Download SVG</button>}
                </figure>
              ))}
            </div>
          ))}
        </div>
      )}
    </>
  )
}

function Barcode({ text }) {
  const total = size(text)
  let x = QUIET
  const bars = []
  widths(text).forEach((w, n) => {
    if (n % 2 === 0) bars.push(<rect key={n} x={x} width={w} height="12" />)
    x += w
  })
  // Width comes from the stylesheet: whole pixels per bar on screen, 0.33 mm per bar on paper.
  return (
    <svg className="barcode" role="img" aria-label={'Barcode: ' + text} viewBox={`0 0 ${total} 12`}
      style={{ '--modules': total }} preserveAspectRatio="none" shapeRendering="crispEdges">
      <rect width={total} height="12" fill="#fff" />
      <g fill="#000">{bars}</g>
    </svg>
  )
}

function download({ key, text }) {
  const url = URL.createObjectURL(new Blob([svg(text)], { type: 'image/svg+xml' }))
  const link = Object.assign(document.createElement('a'), { href: url, download: `${key}-${text.replace(/[^\w.-]+/g, '_')}.svg` })
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

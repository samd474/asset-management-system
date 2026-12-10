// Code 128 encoder. Code 128 is the usual choice for asset labels: any handheld
// scanner reads it, and it holds letters, digits and symbols.

// Bar and space widths for symbol values 0-106 (106 is the stop pattern).
const PATTERNS = (
  '212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 ' +
  '123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 ' +
  '232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 ' +
  '313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 ' +
  '111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 ' +
  '111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 ' +
  '114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112'
).split(' ')
export { PATTERNS }

const START_B = 104, START_C = 105, TO_B = 100, TO_C = 99, STOP = 106
export const QUIET = 10 // blank modules needed on each side
export const MAX_LENGTH = 40

/** Characters a Code 128 label can't hold (anything outside printable ASCII). */
export function unsupported(text) {
  return [...new Set([...text].filter(c => c < ' ' || c > '~'))]
}

const digitsFrom = (text, i) => {
  let n = 0
  while (i + n < text.length && text[i + n] >= '0' && text[i + n] <= '9') n++
  return n
}

/**
 * Symbol values for text, check digit and stop included. Runs of digits use code set C
 * (two digits per symbol), which keeps numeric serials short enough to fit a small label.
 */
export function encode(text) {
  if (!text) throw new Error('Nothing to encode')
  if (unsupported(text).length) throw new Error('Unsupported characters')
  const values = []
  let i = 0
  let set
  const lead = digitsFrom(text, 0)
  if (lead >= 4 || (lead === 2 && text.length === 2)) {
    set = 'C'; values.push(START_C)
  } else {
    set = 'B'; values.push(START_B)
  }
  while (i < text.length) {
    if (set === 'C') {
      if (digitsFrom(text, i) >= 2) {
        values.push(Number(text.slice(i, i + 2))); i += 2
        continue
      }
      set = 'B'; values.push(TO_B)
    }
    let run = digitsFrom(text, i)
    if (run >= 6 || (run >= 4 && i + run === text.length)) {
      if (run % 2) { values.push(text.charCodeAt(i) - 32); i++ }
      set = 'C'; values.push(TO_C)
      continue
    }
    values.push(text.charCodeAt(i) - 32); i++
  }
  const check = values.reduce((sum, v, pos) => sum + v * Math.max(pos, 1), 0) % 103
  return [...values, check, STOP]
}

/** Alternating bar/space widths in modules, starting with a bar. */
export const widths = text => encode(text).flatMap(v => [...PATTERNS[v]].map(Number))

/** Width of the whole symbol in modules, quiet zones included. */
export const size = text => widths(text).reduce((a, b) => a + b, 0) + 2 * QUIET

/** SVG markup, for downloading. Bars are black on white whatever the page theme. */
export function svg(text, { module = 0.33, height = 12 } = {}) {
  const total = size(text)
  let x = QUIET
  const bars = []
  widths(text).forEach((w, n) => {
    if (n % 2 === 0) bars.push(`<rect x="${x}" width="${w}" height="${height}"/>`)
    x += w
  })
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${(total * module).toFixed(2)}mm" height="${(height * module * 4).toFixed(2)}mm" ` +
    `viewBox="0 0 ${total} ${height}" preserveAspectRatio="none" shape-rendering="crispEdges">` +
    `<rect width="${total}" height="${height}" fill="#fff"/><g fill="#000">${bars.join('')}</g></svg>`
}

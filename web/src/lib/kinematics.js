const D2R = Math.PI / 180
const GEOMETRY = {
  baseHeight: 0.165,
  link1: 0.31,
  link2: 0.285,
  wristOffset: 0.048,
  flangeOffset: 0.066,
  toolLength: 0.112,
}

function identity() {
  return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
}

function multiply(a, b) {
  const out = new Array(16).fill(0)
  for (let row = 0; row < 4; row += 1) {
    for (let col = 0; col < 4; col += 1) {
      let value = 0
      for (let k = 0; k < 4; k += 1) value += a[row * 4 + k] * b[k * 4 + col]
      out[row * 4 + col] = value
    }
  }
  return out
}

function rotY(deg) {
  const a = deg * D2R
  const c = Math.cos(a)
  const s = Math.sin(a)
  return [c, 0, s, 0, 0, 1, 0, 0, -s, 0, c, 0, 0, 0, 0, 1]
}

function rotZ(deg) {
  const a = deg * D2R
  const c = Math.cos(a)
  const s = Math.sin(a)
  return [c, -s, 0, 0, s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
}

function transY(value) {
  return [1, 0, 0, 0, 0, 1, 0, value, 0, 0, 1, 0, 0, 0, 0, 1]
}

export function computeChain(joints) {
  const g = GEOMETRY
  let m = identity()
  const points = []
  const point = () => ({ x: m[3] * 1000, y: m[7] * 1000, z: m[11] * 1000 })
  points.push(point())
  m = multiply(m, rotY(joints[0]))
  points.push(point())
  m = multiply(m, transY(g.baseHeight))
  m = multiply(m, rotZ(joints[1]))
  points.push(point())
  m = multiply(m, transY(g.link1))
  m = multiply(m, rotZ(joints[2]))
  points.push(point())
  m = multiply(m, transY(g.link2))
  m = multiply(m, rotY(joints[3]))
  points.push(point())
  m = multiply(m, transY(g.wristOffset))
  m = multiply(m, rotZ(joints[4]))
  points.push(point())
  m = multiply(m, transY(g.flangeOffset))
  m = multiply(m, rotY(joints[5]))
  points.push(point())
  m = multiply(m, transY(g.toolLength))
  points.push(point())
  return points
}

export function tipPosition(joints) {
  return computeChain(joints)[7]
}

export function formatNumber(value, digits = 1) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  return number.toFixed(digits)
}

export function formatSigned(value, digits = 1) {
  const number = Number(value)
  if (!Number.isFinite(number)) return '—'
  return (number >= 0 ? '+' : '') + number.toFixed(digits)
}

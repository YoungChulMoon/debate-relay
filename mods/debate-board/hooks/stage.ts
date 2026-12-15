// 관제 무대: 아래 중계 구, 왼쪽 Claude, 오른쪽 Gemini. Svg 하나로 의사 3D + SMIL 애니메이션.
// VS Code 는 Svg 를 이미지로 그린다: 스크립트·hover 없음, SMIL 은 재생된다. 순수 함수라 브라우저에서 미리 볼 수 있다.

export type Stage = 'idle' | 'r1' | 'r2' | 'r3' | 'waiting'
export type JobState = 'running' | 'done' | 'error' | ''
export type StageInput = {
  stage: Stage
  caption: string
  jobs?: { claude?: JobState; gemini?: JobState }
}

const W = 520
const H = 300
type Pt = { x: number; y: number; r: number }
// 가운데 중계 구가 가장 크고 양옆은 작다. 지금 말하는 쪽(running)은 커지고 전기가 튄다.
const O: Pt = { x: 260, y: 186, r: 50 } // 중계 구
const SIDE = { x: 92, y: 100, small: 22, lead: 32 }

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

// 원근 바닥: 소실점으로 모이는 선 + 가로선, 위로 갈수록 흐려진다
function floor(): string {
  const vx = W / 2, vy = 182, base = H
  let s = '<g stroke="#5B6B8C" stroke-width="0.8" mask="url(#floorFade)">'
  for (let i = -8; i <= 8; i++) s += `<line x1="${vx}" y1="${vy}" x2="${vx + i * 70}" y2="${base}" />`
  for (let k = 1; k <= 6; k++) {
    const t = k / 6, y = vy + (base - vy) * t * t
    s += `<line x1="0" y1="${y.toFixed(1)}" x2="${W}" y2="${y.toFixed(1)}" />`
  }
  return s + '</g>'
}

// 구 하나: 바닥 그림자 + 후광 + 본체(방사형) + 하이라이트 + 기울어진 궤도 고리
function sphere(p: { x: number; y: number; r: number }, id: string, opt: { glow: number; spin: number; bob: number; dim?: boolean }): string {
  const ringRx = p.r * 1.55, ringRy = p.r * 0.36
  const dur = `${opt.spin}s`
  return `
  <ellipse cx="${p.x}" cy="${p.y + p.r + 22}" rx="${p.r * 0.95}" ry="${p.r * 0.22}" fill="url(#shadow)">
    <animate attributeName="rx" values="${p.r * 0.95};${p.r * 0.8};${p.r * 0.95}" dur="${opt.bob}s" repeatCount="indefinite"/>
  </ellipse>
  <g opacity="${opt.dim ? 0.45 : 1}">
    <animateTransform attributeName="transform" type="translate" values="0 0;0 -6;0 0" dur="${opt.bob}s" repeatCount="indefinite"/>
    <circle cx="${p.x}" cy="${p.y}" r="${p.r * 1.7}" fill="url(#${id}Halo)" opacity="${opt.glow}">
      <animate attributeName="opacity" values="${opt.glow};${opt.glow * 0.45};${opt.glow}" dur="${Math.max(0.6, opt.spin / 3)}s" repeatCount="indefinite"/>
    </circle>
    <ellipse cx="${p.x}" cy="${p.y}" rx="${ringRx}" ry="${ringRy}" fill="none" stroke="url(#${id}Ring)" stroke-width="1.6"
      stroke-dasharray="6 10" transform="rotate(-14 ${p.x} ${p.y})" opacity="0.55">
      <animate attributeName="stroke-dashoffset" from="0" to="-160" dur="${dur}" repeatCount="indefinite"/>
    </ellipse>
    <circle cx="${p.x}" cy="${p.y}" r="${p.r}" fill="url(#${id}Body)"/>
    <ellipse cx="${p.x - p.r * 0.32}" cy="${p.y - p.r * 0.4}" rx="${p.r * 0.38}" ry="${p.r * 0.24}" fill="#fff" opacity="0.35"/>
    <path d="M ${p.x - ringRx} ${p.y} A ${ringRx} ${ringRy} 0 0 0 ${p.x + ringRx} ${p.y}" fill="none" stroke="url(#${id}Ring)" stroke-width="2"
      stroke-dasharray="6 10" transform="rotate(-14 ${p.x} ${p.y})">
      <animate attributeName="stroke-dashoffset" from="0" to="-160" dur="${dur}" repeatCount="indefinite"/>
    </path>
  </g>`
}

// 경로를 따라 흐르는 빛 입자 n개
function particles(path: string, color: string, n: number, dur: number, size = 3.2): string {
  let s = ''
  for (let k = 0; k < n; k++) {
    const begin = ((dur / n) * k).toFixed(2)
    s += `<circle r="${size}" fill="${color}" filter="url(#glow)" opacity="0">
      <animateMotion dur="${dur}s" begin="${begin}s" repeatCount="indefinite" path="${path}"/>
      <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.8;1" dur="${dur}s" begin="${begin}s" repeatCount="indefinite"/>
    </circle>`
  }
  return s
}

// ── 전기 효과: 지그재그 번개가 몇 가지 모양 사이를 끊어지듯 바뀌며 깜빡인다 (빠지직)
type Curve = [number, number, number, number, number, number] // x1 y1 cx cy x2 y2 (2차 베지어)
let seed = 7
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647

function jag([x1, y1, cx, cy, x2, y2]: Curve, amp: number, n: number): string {
  let d = `M ${x1} ${y1}`
  for (let k = 1; k < n; k++) {
    const t = k / n, u = 1 - t
    const x = u * u * x1 + 2 * u * t * cx + t * t * x2
    const y = u * u * y1 + 2 * u * t * cy + t * t * y2
    const tx = 2 * u * (cx - x1) + 2 * t * (x2 - cx), ty = 2 * u * (cy - y1) + 2 * t * (y2 - cy)
    const len = Math.hypot(tx, ty) || 1
    const off = (rnd() * 2 - 1) * amp * Math.sin(Math.PI * t) // 양 끝은 붙고 가운데가 튄다
    d += ` L ${(x - (ty / len) * off).toFixed(1)} ${(y + (tx / len) * off).toFixed(1)}`
  }
  return `${d} L ${x2} ${y2}`
}

function bolt(c: Curve, color: string, o: { amp?: number; n?: number; dur?: number; begin?: number; width?: number } = {}): string {
  const { amp = 12, n = 14, dur = 0.5, begin = 0, width = 2.6 } = o
  const shapes = Array.from({ length: 6 }, () => jag(c, amp, n)).join(';')
  const flick = `<animate attributeName="opacity" values="1;0.25;0.95;0;0.8;1;0.1" dur="${(dur * 1.7).toFixed(2)}s" begin="${begin}s" calcMode="discrete" repeatCount="indefinite"/>`
  const morph = `<animate attributeName="d" values="${shapes}" dur="${dur}s" begin="${begin}s" calcMode="discrete" repeatCount="indefinite"/>`
  return `<g filter="url(#zap)">
    <path fill="none" stroke="${color}" stroke-width="${width + 2.4}" stroke-linejoin="round" opacity="0.5">${morph}${flick}</path>
    <path fill="none" stroke="#FFFFFF" stroke-width="${width * 0.5}" stroke-linejoin="round">${morph}${flick}</path>
  </g>`
}

// 구 표면에서 튀는 짧은 스파크 (보였다 사라졌다)
function sparks(p: { x: number; y: number; r: number }, color: string, count: number): string {
  let s = ''
  for (let k = 0; k < count; k++) {
    const a = rnd() * Math.PI * 2, a2 = a + (rnd() - 0.5) * 0.8
    const x1 = p.x + Math.cos(a) * p.r, y1 = p.y + Math.sin(a) * p.r
    const x2 = p.x + Math.cos(a2) * p.r * 1.75, y2 = p.y + Math.sin(a2) * p.r * 1.75
    const c: Curve = [+x1.toFixed(1), +y1.toFixed(1), +((x1 + x2) / 2).toFixed(1), +((y1 + y2) / 2).toFixed(1), +x2.toFixed(1), +y2.toFixed(1)]
    const dur = (0.9 + rnd() * 1.4).toFixed(2)
    s += `<g opacity="0"><animate attributeName="opacity" values="0;0;1;0;0;0.9;0;0" dur="${dur}s" calcMode="discrete" repeatCount="indefinite"/>
      ${bolt(c, color, { amp: 5, n: 5, dur: 0.3, width: 1.6 })}</g>`
  }
  return s
}

function badge(p: { x: number; y: number; r: number }, job: JobState | undefined): string {
  if (job === 'done') return `<text x="${p.x + p.r * 0.75}" y="${p.y - p.r * 0.7}" font-size="18" fill="#3FB950" font-family="sans-serif">✓</text>`
  if (job === 'error') return `<text x="${p.x + p.r * 0.75}" y="${p.y - p.r * 0.7}" font-size="18" fill="#F85149" font-family="sans-serif">!</text>`
  return ''
}

const STAGE_LABEL: Record<Stage, string> = {
  idle: '대기 중',
  r1: '1라운드 · 독립 의견 (서로 못 봄)',
  r2: '2라운드 · 교차 반박',
  r3: '3라운드 · 재반박·정리',
  waiting: '판정 대기',
}

// 구 표면에서 상대 쪽을 향한 점
function edge(p: Pt, q: Pt, k = 1): [number, number] {
  const dx = q.x - p.x, dy = q.y - p.y, d = Math.hypot(dx, dy) || 1
  return [+(p.x + (dx / d) * p.r * k).toFixed(1), +(p.y + (dy / d) * p.r * k).toFixed(1)]
}
// p → q 번개 곡선 (bend 만큼 위로 휜다)
function link(p: Pt, q: Pt, bend: number): Curve {
  const [x1, y1] = edge(p, q), [x2, y2] = edge(q, p)
  return [x1, y1, (x1 + x2) / 2, (y1 + y2) / 2 - bend, x2, y2]
}
const curvePath = ([x1, y1, cx, cy, x2, y2]: Curve) => `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`

export function stageSvg(input: StageInput): string {
  const { stage, jobs = {} } = input
  seed = 7 // 같은 입력이면 같은 그림
  const run = (m: 'claude' | 'gemini') => jobs[m] === 'running'
  const active = stage !== 'idle' && stage !== 'waiting'
  const orbHot = stage === 'waiting'
  const C: Pt = { x: SIDE.x, y: SIDE.y, r: run('claude') ? SIDE.lead : SIDE.small }
  const G: Pt = { x: W - SIDE.x, y: SIDE.y, r: run('gemini') ? SIDE.lead : SIDE.small }
  const CC = '#F0A27E', GC = '#8AB4F8', OC = '#7EE8FA', AMBER = '#F2B544'

  let fx = ''
  if (stage === 'r1') {
    // 중계 구가 두 모델에게 같은 질문을 쏜다. 벽 너머는 서로 못 본다
    for (const [q, m] of [[C, 'claude'], [G, 'gemini']] as const) {
      const c = link(O, q, 30)
      fx += bolt(c, OC, { amp: run(m) ? 20 : 9, width: run(m) ? 2.6 : 1.6, begin: m === 'gemini' ? 0.2 : 0 })
      fx += particles(curvePath(c), '#BFF6FF', 2, 2.2, 2.6)
    }
    fx += `<rect x="${W / 2 - 6}" y="48" width="12" height="80" rx="4" fill="url(#wall)" opacity="0.8">
      <animate attributeName="opacity" values="0.5;0.9;0.5" dur="3s" repeatCount="indefinite"/></rect>`
  } else if (stage === 'r2') {
    // 교차 반박: 위 아치로 서로에게 번개. 말하는 쪽이 굵고 세다
    const one = run('claude') !== run('gemini') // 한쪽만 말하는 중이면 그쪽 번개만 굵게
    const cg = link(C, G, 70), gc = link(G, C, 70)
    if (!one || run('claude')) fx += bolt(cg, CC, { amp: run('claude') ? 22 : 9, width: run('claude') ? 3 : 1.5 }) + particles(curvePath(cg), '#FFC9AE', 3, 2.4, 3)
    if (!one || run('gemini')) fx += bolt(gc, GC, { amp: run('gemini') ? 22 : 9, width: run('gemini') ? 3 : 1.5, begin: 0.15 }) + particles(curvePath(gc), '#C3D8FF', 3, 2.4, 3)
  } else if (stage === 'r3') {
    // 정리: 두 모델이 중계 구로 모은다
    for (const [q, m, col] of [[C, 'claude', CC], [G, 'gemini', GC]] as const) {
      const c = link(q, O, 30)
      fx += bolt(c, col, { amp: run(m) ? 20 : 9, width: run(m) ? 2.6 : 1.6, begin: m === 'gemini' ? 0.2 : 0 })
      fx += particles(curvePath(c), col === CC ? '#FFC9AE' : '#C3D8FF', 3, 2, 3)
    }
  } else if (stage === 'waiting') {
    // 판정 대기: 중계 구에서 퍼지는 파동 + 표면 스파크
    for (let k = 0; k < 3; k++) {
      fx += `<circle cx="${O.x}" cy="${O.y}" r="${O.r}" fill="none" stroke="${AMBER}" stroke-width="2" opacity="0">
        <animate attributeName="r" values="${O.r};${O.r * 2.6}" dur="3s" begin="${k}s" repeatCount="indefinite"/>
        <animate attributeName="opacity" values="0.8;0" dur="3s" begin="${k}s" repeatCount="indefinite"/>
      </circle>`
    }
  }
  // 앞에 그릴 스파크 (구 위에 튄다)
  let front = ''
  if (run('claude')) front += sparks(C, CC, 5)
  if (run('gemini')) front += sparks(G, GC, 5)
  if (orbHot) front += sparks(O, AMBER, 6)
  else if (active) front += sparks(O, OC, 3)

  const defs = `
  <defs>
    <filter id="zap" x="-50%" y="-50%" width="200%" height="200%">
      <feGaussianBlur stdDeviation="2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="glow" x="-100%" y="-100%" width="300%" height="300%">
      <feGaussianBlur stdDeviation="2.4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <radialGradient id="cBody" cx="38%" cy="32%" r="70%"><stop offset="0" stop-color="#FFD2BC"/><stop offset="0.45" stop-color="#D97757"/><stop offset="1" stop-color="#5E2614"/></radialGradient>
    <radialGradient id="gBody" cx="38%" cy="32%" r="70%"><stop offset="0" stop-color="#D6E4FF"/><stop offset="0.45" stop-color="#4285F4"/><stop offset="0.8" stop-color="#7B5BD6"/><stop offset="1" stop-color="#241A5C"/></radialGradient>
    <radialGradient id="oBody" cx="38%" cy="32%" r="70%"><stop offset="0" stop-color="${orbHot ? '#FFF1C9' : '#E8FDFF'}"/><stop offset="0.5" stop-color="${orbHot ? '#F2B544' : '#3FC1D6'}"/><stop offset="1" stop-color="${orbHot ? '#5C3A06' : '#0B3B4A'}"/></radialGradient>
    <radialGradient id="cHalo"><stop offset="0" stop-color="#D97757" stop-opacity="0.75"/><stop offset="1" stop-color="#D97757" stop-opacity="0"/></radialGradient>
    <radialGradient id="gHalo"><stop offset="0" stop-color="#5B8DEF" stop-opacity="0.75"/><stop offset="1" stop-color="#5B8DEF" stop-opacity="0"/></radialGradient>
    <radialGradient id="oHalo"><stop offset="0" stop-color="${orbHot ? '#F2B544' : '#3FC1D6'}" stop-opacity="0.8"/><stop offset="1" stop-color="#3FC1D6" stop-opacity="0"/></radialGradient>
    <linearGradient id="cRing"><stop offset="0" stop-color="#FFB899"/><stop offset="1" stop-color="#D97757"/></linearGradient>
    <linearGradient id="gRing"><stop offset="0" stop-color="#9CC0FF"/><stop offset="1" stop-color="#9B72CB"/></linearGradient>
    <linearGradient id="oRing"><stop offset="0" stop-color="#BFF6FF"/><stop offset="1" stop-color="${orbHot ? '#F2B544' : '#3FC1D6'}"/></linearGradient>
    <linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9AA4B2" stop-opacity="0"/><stop offset="0.5" stop-color="#C9D1DC"/><stop offset="1" stop-color="#9AA4B2" stop-opacity="0"/></linearGradient>
    <radialGradient id="shadow"><stop offset="0" stop-color="#000" stop-opacity="0.55"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>
    <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff" stop-opacity="0.5"/></linearGradient>
    <mask id="floorFade"><rect width="${W}" height="${H}" fill="url(#fade)"/></mask>
  </defs>`

  const speakerGlow = (m: 'claude' | 'gemini') => (run(m) ? 1 : active ? 0.4 : 0.25)
  const speakerSpin = (m: 'claude' | 'gemini') => (run(m) ? 2.2 : 7)

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${defs}
  ${floor()}
  ${fx}
  ${sphere(C, 'c', { glow: speakerGlow('claude'), spin: speakerSpin('claude'), bob: 4.2, dim: stage === 'idle' || (active && !run('claude') && run('gemini')) })}
  ${sphere(G, 'g', { glow: speakerGlow('gemini'), spin: speakerSpin('gemini'), bob: 4.8, dim: stage === 'idle' || (active && !run('gemini') && run('claude')) })}
  ${sphere(O, 'o', { glow: orbHot ? 1 : active ? 0.8 : 0.5, spin: orbHot ? 3 : 5, bob: 3.6 })}
  ${front}
  ${badge(C, jobs.claude)}${badge(G, jobs.gemini)}
  <g font-family="sans-serif" text-anchor="middle">
    <text x="${C.x}" y="${C.y + C.r + 20}" font-size="${run('claude') ? 14 : 12}" font-weight="600" fill="#E8B4A0">Claude</text>
    <text x="${G.x}" y="${G.y + G.r + 20}" font-size="${run('gemini') ? 14 : 12}" font-weight="600" fill="#A9C4F5">Gemini</text>
    <text x="${O.x}" y="${H - 8}" font-size="11" fill="#8B949E">중계</text>
    <text x="${W / 2}" y="20" font-size="13" font-weight="600" fill="#C9D1D9">${esc(input.caption)}</text>
    <text x="${W / 2}" y="38" font-size="11" fill="#8B949E">${esc(STAGE_LABEL[stage])}</text>
  </g>
</svg>`
}

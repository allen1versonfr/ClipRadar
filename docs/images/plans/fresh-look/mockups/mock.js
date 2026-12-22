// Shared pieces of the mock-ups: the menu, made-up stream pictures and the signal.
const IC = {
  Home: 'M10 2 2 8.6V17a1 1 0 0 0 1 1h4.5v-5h5v5H17a1 1 0 0 0 1-1V8.6z', Moments: 'M2 8h2.4v4H2zM5.7 5.5h2.4v9H5.7zM9.4 1.5h2.4v17H9.4zM13.1 6h2.4v8h-2.4zM16.8 8.5H19v3h-2.2z',
  Exports: 'M10 1.5 5 7h3.4v5.5h3.2V7H15zM2 11h3v4.2h10V11h3v6a1.2 1.2 0 0 1-1.2 1.2H3.2A1.2 1.2 0 0 1 2 17z',
  Schedule: 'M5 1.5h2.4V4h5.2V1.5H15V4h2a1 1 0 0 1 1 1v2.4H2V5a1 1 0 0 1 1-1h2zM2 9.2h16V17a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1zM11 12v3.4h4V12z',
  Results: 'M2 11h4v7H2zM8 6.5h4V18H8zM14 2h4v16h-4z', Streamers: 'M10 2a4 4 0 1 1 0 8 4 4 0 0 1 0-8zM2.5 18c0-4 3.2-6.4 7.5-6.4s7.5 2.4 7.5 6.4z',
  History: 'M10 1.8a8.2 8.2 0 1 1 0 16.4 8.2 8.2 0 0 1 0-16.4zM8.8 5.5v5.2l4 2.6 1.3-1.9-2.9-1.9v-4z',
  'Export VOD': 'M3 3h14a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM3.6 5v2.2h2V5zM3.6 8.9v2.2h2V8.9zM3.6 12.8V15h2v-2.2zM14.4 5v2.2h2V5zM14.4 8.9v2.2h2V8.9zM14.4 12.8V15h2v-2.2z',
  Segments: 'M2 5h4.2v10H2zM7.9 5h6.2v10H7.9zM15.8 5H18v10h-2.2z', Settings: 'M2 4.4h7.2a2.6 2.6 0 0 1 5 0H18v2.2h-3.8a2.6 2.6 0 0 1-5 0H2zM2 13.4h2.8a2.6 2.6 0 0 1 5 0H18v2.2H9.8a2.6 2.6 0 0 1-5 0H2z' }
const rail = on => `<nav class="rail"><div class="logo">Clip<br>Radar</div>${Object.entries(IC).map(([n, d]) => `<a class="${n === on ? 'on' : ''} ${['Schedule', 'Export VOD'].includes(n) ? 'gap' : ''}"><svg viewBox="0 0 20 20" width="20" height="20"><path fill="currentColor" fill-rule="evenodd" d="${d}"/></svg>${n}${n === 'Moments' ? '<b>14</b>' : ''}</a>`).join('')}</nav>`
const rnd = seed => () => (seed = (seed * 16807) % 2147483647) / 2147483647
// a made-up streamer: head, headphones, shoulders, on their room's light
const cam = (bg, light, skin, top) => `<rect width="160" height="100" fill="${bg}"/><circle cx="128" cy="20" r="34" fill="${light}" opacity=".35"/><rect x="8" y="10" width="30" height="42" rx="3" fill="${light}" opacity=".22"/>
  <path d="M34 100c0-24 20-32 46-32s46 8 46 32z" fill="${top}"/><rect x="71" y="56" width="18" height="18" fill="${skin}"/><ellipse cx="80" cy="42" rx="19" ry="23" fill="${skin}"/><path d="M60 40c-2-26 42-26 40 0-6-12-34-12-40 0z" fill="#17120f"/>
  <path d="M58 44c0-34 44-34 44 0" fill="none" stroke="#e8e8e8" stroke-width="4"/><rect x="54" y="38" width="9" height="16" rx="4" fill="#e8e8e8"/><rect x="97" y="38" width="9" height="16" rx="4" fill="#e8e8e8"/><ellipse cx="80" cy="54" rx="6" ry="4.5" fill="#3a1512"/><circle cx="73" cy="42" r="2" fill="#17120f"/><circle cx="87" cy="42" r="2" fill="#17120f"/>`
const GAMES = [
  `<rect width="160" height="180" fill="#ff8a4c"/><circle cx="80" cy="66" r="24" fill="#ffd27a"/><path d="M0 84 30 60 60 80 95 54 130 78 160 62v30H0z" fill="#7a2f52"/><rect y="88" width="160" height="92" fill="#3b2338"/><path d="M68 88h24l60 92H8z" fill="#241a2b"/><path d="M79 96h2l3 18h-8zM77 124h6l4 26H73z" fill="#ffd27a"/><path d="M54 142h52l8 26H46z" fill="#e0344b"/><path d="M62 130h36l8 14H54z" fill="#1b1220"/>`,
  `<rect width="160" height="180" fill="#1d2b3a"/><path d="M0 0h54v180H0zM106 0h54v180h-54z" fill="#2c4258"/><path d="M54 40h52v96H54z" fill="#6fa7c7"/><path d="M0 180 54 136h52l54 44z" fill="#16202b"/><path d="M74 84h12v34H74zM76 72h8v10h-8z" fill="#0d1319"/><path d="M96 180l8-44 14 4 20 40z" fill="#0b0f14"/><path d="M80 88v-10M80 104v10M72 96H62M88 96h10" stroke="#fff" stroke-width="2"/>`,
  `<rect width="160" height="180" fill="#79c3ee"/><path d="M0 78h40V58h40v30h40V68h40v112H0z" fill="#4f9e3f"/><path d="M0 100h40V88h40v22h40V96h40v84H0z" fill="#7b5534"/><path d="M100 40h36v28h-36z" fill="#2f7a35"/><path d="M114 68h8v22h-8z" fill="#5a3a20"/><path d="M50 120h22v26H50zM88 136h24v20H88z" fill="#5bd6e6"/>`,
  `<rect width="160" height="180" fill="#3d2a1f"/><rect y="0" width="160" height="60" fill="#6b4a33"/><rect x="14" y="10" width="50" height="34" fill="#8a6445"/><rect x="96" y="10" width="50" height="34" fill="#8a6445"/><rect y="106" width="160" height="74" fill="#c9b8a2"/><ellipse cx="80" cy="124" rx="50" ry="17" fill="#e9e4da"/><ellipse cx="80" cy="112" rx="34" ry="24" fill="#b8692a"/><ellipse cx="70" cy="104" rx="12" ry="7" fill="#dd9448"/>`,
  `<rect width="160" height="180" fill="#0d1030"/><path d="M0 30h30v110H0zM36 10h34v130H36zM98 24h28v116H98zM132 0h28v140h-28z" fill="#1c2258"/><g fill="#ffcf6a"><path d="M42 20h6v6h-6zM56 20h6v6h-6zM42 40h6v6h-6zM56 60h6v6h-6zM104 40h6v6h-6zM114 62h6v6h-6zM140 20h6v6h-6zM8 50h6v6H8z"/></g><path d="M0 140h160v40H0z" fill="#242a5e"/><circle cx="30" cy="150" r="8" fill="#ff5b8a" opacity=".7"/><circle cx="120" cy="154" r="11" fill="#58d0ff" opacity=".6"/>`,
  `<rect width="160" height="180" fill="#0b0d0c"/><path d="M50 40h60v110H50z" fill="#1a211d"/><path d="M80 60 130 180H30z" fill="#e9f2c8" opacity=".25"/><path d="M72 74h16v40H72zM74 60h12v12H74z" fill="#000"/><circle cx="77" cy="66" r="1.6" fill="#ff4b4b"/><circle cx="83" cy="66" r="1.6" fill="#ff4b4b"/>` ]
const CAMS = [['#2a1e4a', '#b06bff', '#e0a27c', '#3b3f4a'], ['#10313a', '#4fd6d0', '#8d5a3c', '#d9d4c8'], ['#3b2320', '#ff9a5a', '#f0c3a0', '#1f3b6b']]
const scene = (i, kind) => { const g = GAMES[i % 6], c = cam(...CAMS[i % 3])
  return kind === 'v' ? `<svg viewBox="0 0 160 284" preserveAspectRatio="xMidYMid slice">${g ? `<g transform="translate(0 104)">${g}</g>` : ''}<svg width="160" height="104" viewBox="0 0 160 100" preserveAspectRatio="xMidYMid slice">${c}</svg></svg>`
    : `<svg viewBox="0 40 160 90" preserveAspectRatio="xMidYMid slice">${g}<svg x="112" y="96" width="46" height="32" viewBox="20 0 120 100" preserveAspectRatio="xMidYMid slice">${c}</svg></svg>` }
const pic = (i, kind = 'v', style = '', inner = '') => `<span class="sc ${kind}" style="${style}">${scene(i, kind)}${inner}</span>`
// the signal: how loud the stream was, with a block where a clip was found
const signal = (w, h, seed, blips = [], sel = -1, n = Math.round(w / 5)) => { const r = rnd(seed); let o = ''
  for (let i = 0; i < n; i++) { const x = i / n; let a = .08 + r() * .2; blips.forEach(b => { a = Math.max(a, (b[1] / 100) * Math.exp(-(((x - b[0]) * n / 2.6) ** 2)) * (.8 + r() * .2)) })
    const k = blips.findIndex(b => Math.abs(b[0] - x) * n < 3.6), hot = k >= 0
    o += `<rect x="${(x * w).toFixed(1)}" y="${(h - a * h).toFixed(1)}" width="${(w / n - 1.6).toFixed(1)}" height="${(a * h).toFixed(1)}" rx="1" fill="${hot ? (k === sel || sel < 0 ? '#2fe36f' : '#8fa398') : '#34443b'}"/>` }
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none">${o}</svg>` }
const sc = n => `<span class="score ${n >= 80 ? 'hi' : n >= 70 ? 'mid' : ''}">${n}</span>`
const show = (on, html) => { document.body.innerHTML = rail(on) + html + '<div class="tag">Mock-up,<br>sample data</div>' }

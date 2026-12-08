// Hand-drawn SVG symbols, art-deco style: gold line work on midnight blue.
// Each symbol is a <symbol> in a 100 x 100 box; a cell shows one with
//   <svg viewBox="0 0 100 100"><use href="#s-CAT"/></svg>

const GOLD = "url(#g-gold)";

const DEFS = `
<linearGradient id="g-gold" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#fbeaa0"/><stop offset=".45" stop-color="#d9b44a"/><stop offset="1" stop-color="#8a6a1c"/>
</linearGradient>
<linearGradient id="g-gold-h" x1="0" y1="0" x2="1" y2="0">
  <stop offset="0" stop-color="#8a6a1c"/><stop offset=".5" stop-color="#fbeaa0"/><stop offset="1" stop-color="#8a6a1c"/>
</linearGradient>
<radialGradient id="g-glow" cx=".5" cy=".5" r=".5">
  <stop offset="0" stop-color="#fbeaa0" stop-opacity=".55"/><stop offset="1" stop-color="#fbeaa0" stop-opacity="0"/>
</radialGradient>
<linearGradient id="g-wood" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#a8723c"/><stop offset="1" stop-color="#6b4321"/>
</linearGradient>
<linearGradient id="g-copper" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#f0a868"/><stop offset=".5" stop-color="#c26a2c"/><stop offset="1" stop-color="#7a3d14"/>
</linearGradient>
<linearGradient id="g-poison" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#b9ff7a"/><stop offset="1" stop-color="#3f9e2b"/>
</linearGradient>
<linearGradient id="g-blue" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#8fd3ff"/><stop offset="1" stop-color="#2a6fb0"/>
</linearGradient>
<clipPath id="c-vial"><path d="M44 30 Q22 42 23 64 Q26 89 50 89 Q74 89 77 64 Q78 42 56 30Z"/></clipPath>
<clipPath id="c-beaker"><path d="M44 40 L22 83 Q20 88 26 88 L74 88 Q80 88 78 83 L56 40Z"/></clipPath>
`;

// A deco sunburst behind the special symbols.
function rays(cx, cy, n, r0, r1, from, to, color, width) {
  let out = "";
  for (let i = 0; i < n; i++) {
    const a = ((from + (to - from) * i / (n - 1)) * Math.PI) / 180;
    out += `<line x1="${cx + r0 * Math.cos(a)}" y1="${cy + r0 * Math.sin(a)}" x2="${cx + r1 * Math.cos(a)}" y2="${cy + r1 * Math.sin(a)}"/>`;
  }
  return `<g stroke="${color}" stroke-width="${width}" stroke-linecap="round">${out}</g>`;
}

const SYMBOLS = {
  // ---- specials -------------------------------------------------------
  WILD: `
    <circle cx="50" cy="50" r="46" fill="url(#g-glow)"/>
    ${rays(50, 96, 11, 30, 92, 200, 340, "#d9b44a", 2.2)}
    <text x="50" y="66" text-anchor="middle" font-family="Georgia, 'Times New Roman', serif" font-size="62"
      font-style="italic" fill="${GOLD}" stroke="#2b1f05" stroke-width="1.2">ψ</text>
    <rect x="24" y="76" width="52" height="16" rx="2" fill="#10202b" stroke="${GOLD}" stroke-width="2"/>
    <text x="50" y="88.5" text-anchor="middle" style="font-family:var(--deco-font)" font-size="12" letter-spacing="3"
      fill="#fbeaa0">WILD</text>`,

  SCAT: `
    ${rays(50, 50, 13, 30, 47, 190, 350, "#d9b44a", 2)}
    <path d="M8 52 Q50 14 92 52 Q50 90 8 52Z" fill="#f3e9d2" stroke="${GOLD}" stroke-width="3"/>
    <circle cx="50" cy="52" r="17" fill="#1f8a7d" stroke="#0c3b35" stroke-width="2"/>
    <circle cx="50" cy="52" r="17" fill="none" stroke="#5fd1c0" stroke-width="1" stroke-dasharray="2 3"/>
    <circle cx="50" cy="52" r="7.5" fill="#0b0b0b"/>
    <circle cx="45" cy="47" r="3" fill="#fff" opacity=".9"/>
    <rect x="20" y="80" width="60" height="14" rx="2" fill="#10202b" stroke="${GOLD}" stroke-width="1.6"/>
    <text x="50" y="90.5" text-anchor="middle" style="font-family:var(--deco-font)" font-size="8.5" letter-spacing="2"
      fill="#fbeaa0">OBSERVE</text>`,

  BOX: `
    <path d="M30 31 L36 12 L44 27Z" fill="#141414" stroke="${GOLD}" stroke-width="1.5"/>
    <path d="M70 31 L64 12 L56 27Z" fill="#141414" stroke="${GOLD}" stroke-width="1.5"/>
    <path d="M14 34 L26 24 L86 24 L74 34Z" fill="#b5834a" stroke="#3e2614" stroke-width="2"/>
    <rect x="14" y="34" width="60" height="56" fill="url(#g-wood)" stroke="#3e2614" stroke-width="2"/>
    <path d="M74 34 L86 24 L86 80 L74 90Z" fill="#5a381b" stroke="#3e2614" stroke-width="2"/>
    <g stroke="#3e2614" stroke-width="1.5" opacity=".7"><line x1="14" y1="52" x2="74" y2="52"/><line x1="14" y1="71" x2="74" y2="71"/></g>
    <text x="44" y="78" text-anchor="middle" font-family="Georgia, serif" font-weight="bold" font-size="44"
      fill="${GOLD}" stroke="#2b1f05" stroke-width="1.2">?</text>`,

  CLICK: `
    <g fill="none" stroke="#9be15d" stroke-width="2.5" stroke-linecap="round" opacity=".9">
      <path d="M70 22 Q78 30 70 38"/><path d="M76 16 Q90 30 76 44"/><path d="M82 10 Q102 30 82 50"/>
    </g>
    <rect x="12" y="44" width="54" height="42" rx="6" fill="#2e3d34" stroke="${GOLD}" stroke-width="2.5"/>
    <path d="M22 70 A17 17 0 0 1 56 70" fill="#f3e9d2" stroke="#2b1f05" stroke-width="1.5"/>
    <line x1="39" y1="70" x2="50" y2="58" stroke="#b23a48" stroke-width="2.5" stroke-linecap="round"/>
    <circle cx="39" cy="70" r="2.5" fill="#2b1f05"/>
    <rect x="22" y="75" width="34" height="6" rx="1" fill="#10202b"/>
    <path d="M66 58 Q76 58 76 48 L76 40" fill="none" stroke="#1a1a1a" stroke-width="4"/>
    <rect x="66" y="26" width="10" height="16" rx="3" fill="#c9c9c9" stroke="#2b1f05" stroke-width="1.5"/>
    <text x="34" y="98" text-anchor="middle" style="font-family:var(--deco-font)" font-size="10" letter-spacing="2"
      fill="#9be15d">CLICK</text>`,

  // ---- high pays --------------------------------------------------------
  CAT: `
    <circle cx="50" cy="52" r="44" fill="url(#g-glow)" opacity=".6"/>
    <path d="M20 34 L26 8 L43 25 Q50 23 57 25 L74 8 L80 34 Q88 50 81 66 Q72 88 50 90 Q28 88 19 66 Q12 50 20 34Z"
      fill="#141414" stroke="${GOLD}" stroke-width="3"/>
    <path d="M26 29 L29 15 L38 25Z" fill="#c96f7d"/><path d="M74 29 L71 15 L62 25Z" fill="#c96f7d"/>
    <path d="M27 50 Q37 40 46 50 Q37 58 27 50Z" fill="#a5e65a"/>
    <path d="M73 50 Q63 40 54 50 Q63 58 73 50Z" fill="#a5e65a"/>
    <ellipse cx="37" cy="49.5" rx="2" ry="6.5" fill="#0b0b0b"/><ellipse cx="63" cy="49.5" rx="2" ry="6.5" fill="#0b0b0b"/>
    <path d="M45 64 L55 64 L50 70Z" fill="#c96f7d"/>
    <path d="M50 70 Q50 76 43 77 M50 70 Q50 76 57 77" fill="none" stroke="#d9b44a" stroke-width="1.6"/>
    <g stroke="#d9b44a" stroke-width="1.2"><line x1="40" y1="68" x2="10" y2="62"/><line x1="40" y1="71" x2="10" y2="72"/>
      <line x1="60" y1="68" x2="90" y2="62"/><line x1="60" y1="71" x2="90" y2="72"/></g>
    <path d="M40 87 L50 82 L60 87 L50 92Z" fill="${GOLD}"/>`,

  VIAL: `
    <rect x="42" y="6" width="16" height="10" rx="2" fill="url(#g-wood)" stroke="#3e2614" stroke-width="1.5"/>
    <path d="M44 16 L44 30 Q22 42 23 64 Q26 89 50 89 Q74 89 77 64 Q78 42 56 30 L56 16Z"
      fill="#14302c" stroke="${GOLD}" stroke-width="3"/>
    <g clip-path="url(#c-vial)">
      <path d="M10 58 Q30 50 50 58 Q70 66 90 58 L90 95 L10 95Z" fill="url(#g-poison)"/>
      <circle cx="35" cy="70" r="2.5" fill="#e6ffcf" opacity=".8"/><circle cx="64" cy="64" r="1.8" fill="#e6ffcf" opacity=".8"/>
      <circle cx="58" cy="80" r="2.2" fill="#e6ffcf" opacity=".7"/>
    </g>
    <path d="M30 46 Q32 40 40 36" fill="none" stroke="#fff" stroke-width="2.5" opacity=".35" stroke-linecap="round"/>
    <circle cx="50" cy="72" r="9" fill="#f3e9d2" stroke="#2b1f05" stroke-width="1.2"/>
    <rect x="45" y="78" width="10" height="6" rx="1" fill="#f3e9d2" stroke="#2b1f05" stroke-width="1.2"/>
    <circle cx="46.5" cy="71" r="2.4" fill="#1a1a1a"/><circle cx="53.5" cy="71" r="2.4" fill="#1a1a1a"/>
    <g stroke="#2b1f05" stroke-width="1"><line x1="48" y1="79" x2="48" y2="84"/><line x1="52" y1="79" x2="52" y2="84"/></g>`,

  HAMMER: `
    <g transform="rotate(-32 50 52)">
      <rect x="45" y="30" width="10" height="64" rx="4" fill="url(#g-wood)" stroke="#3e2614" stroke-width="2"/>
      <g stroke="#3e2614" stroke-width="1" opacity=".6"><line x1="45" y1="80" x2="55" y2="80"/><line x1="45" y1="85" x2="55" y2="85"/></g>
      <path d="M18 14 L76 14 L84 20 L84 32 L76 38 L18 38 Q14 26 18 14Z" fill="url(#g-gold)" stroke="#2b1f05" stroke-width="2.5"/>
      <g stroke="#8a6a1c" stroke-width="1.5"><line x1="30" y1="16" x2="30" y2="36"/><line x1="64" y1="16" x2="64" y2="36"/></g>
    </g>`,

  ATOM: `
    <g fill="none" stroke="${GOLD}" stroke-width="3">
      <ellipse cx="50" cy="50" rx="42" ry="15"/>
      <ellipse cx="50" cy="50" rx="42" ry="15" transform="rotate(60 50 50)"/>
      <ellipse cx="50" cy="50" rx="42" ry="15" transform="rotate(-60 50 50)"/>
    </g>
    <circle cx="45" cy="46" r="7" fill="#b23a48"/><circle cx="55" cy="47" r="7" fill="#d9d2c0"/>
    <circle cx="47" cy="55" r="7" fill="#d9d2c0"/><circle cx="56" cy="55" r="7" fill="#b23a48"/>
    <circle cx="8" cy="50" r="4.5" fill="#5fd1c0"/><circle cx="71" cy="86.4" r="4.5" fill="#5fd1c0"/>
    <circle cx="71" cy="13.6" r="4.5" fill="#5fd1c0"/>`,

  // ---- low pays -----------------------------------------------------------
  BEAKER: `
    <path d="M40 10 L60 10 L60 15 L57 15 L57 40 L79 83 Q82 90 74 90 L26 90 Q18 90 21 83 L43 40 L43 15 L40 15Z"
      fill="#152b3a" stroke="#c9b27a" stroke-width="2.5"/>
    <g clip-path="url(#c-beaker)"><path d="M10 64 Q30 58 50 64 Q70 70 90 64 L90 95 L10 95Z" fill="url(#g-blue)"/></g>
    <g stroke="#c9b27a" stroke-width="1.5"><line x1="44" y1="50" x2="51" y2="50"/><line x1="40" y1="58" x2="47" y2="58"/></g>`,

  MAGNET: `
    <path d="M28 22 L28 54 A22 22 0 0 0 72 54 L72 22" fill="none" stroke="#7a1f2b" stroke-width="19"/>
    <path d="M28 22 L28 54 A22 22 0 0 0 72 54 L72 22" fill="none" stroke="#c0394a" stroke-width="14"/>
    <rect x="18" y="12" width="20" height="14" fill="#d8dee2" stroke="#2b2b2b" stroke-width="2"/>
    <rect x="62" y="12" width="20" height="14" fill="#d8dee2" stroke="#2b2b2b" stroke-width="2"/>
    <g fill="none" stroke="#c9b27a" stroke-width="1.6" stroke-dasharray="3 3"><path d="M38 10 Q50 0 62 10"/></g>`,

  PRISM: `
    <line x1="2" y1="62" x2="38" y2="52" stroke="#fff" stroke-width="3"/>
    <g stroke-width="3.2">
      <line x1="62" y1="52" x2="98" y2="38" stroke="#e5484d"/><line x1="62" y1="53" x2="98" y2="46" stroke="#f59e0b"/>
      <line x1="62" y1="54" x2="98" y2="54" stroke="#facc15"/><line x1="62" y1="55" x2="98" y2="62" stroke="#22c55e"/>
      <line x1="62" y1="56" x2="98" y2="70" stroke="#3b82f6"/><line x1="62" y1="57" x2="98" y2="78" stroke="#8b5cf6"/>
    </g>
    <path d="M50 14 L82 80 L18 80Z" fill="#bfe9ff" fill-opacity=".28" stroke="#c9b27a" stroke-width="2.5"/>`,

  COIL: `
    <rect x="12" y="45" width="76" height="10" rx="2" fill="#5b6770"/>
    <g fill="none" stroke="url(#g-copper)" stroke-width="5">
      ${[0, 1, 2, 3, 4, 5].map((i) => `<ellipse cx="${25 + 10 * i}" cy="50" rx="6" ry="22"/>`).join("")}
    </g>
    <g fill="none" stroke="#c26a2c" stroke-width="3" stroke-linecap="round"><path d="M19 64 L8 82"/><path d="M81 64 L92 82"/></g>`,
};

// The comic dead cat: flat on its back, legs in the air, X eyes, tongue out.
SYMBOLS.DEAD_CAT = `
  <ellipse cx="54" cy="90" rx="42" ry="4" fill="#000" opacity=".4"/>
  <ellipse cx="54" cy="13" rx="15" ry="4" fill="none" stroke="#fbeaa0" stroke-width="2.2"/>
  <g stroke="#141414" stroke-width="6.5" stroke-linecap="round">
    <line x1="40" y1="66" x2="35" y2="31"/><line x1="50" y1="64" x2="50" y2="28"/>
    <line x1="64" y1="64" x2="64" y2="28"/><line x1="74" y1="66" x2="79" y2="32"/>
  </g>
  <g fill="#141414" stroke="${GOLD}" stroke-width="1.3">
    <circle cx="35" cy="29" r="4.5"/><circle cx="50" cy="26" r="4.5"/><circle cx="64" cy="26" r="4.5"/><circle cx="79" cy="30" r="4.5"/>
  </g>
  <path d="M82 76 Q97 74 94 60 Q92 50 98 46" fill="none" stroke="#141414" stroke-width="5" stroke-linecap="round"/>
  <ellipse cx="57" cy="74" rx="28" ry="14" fill="#141414" stroke="${GOLD}" stroke-width="2.5"/>
  <ellipse cx="57" cy="70" rx="17" ry="6" fill="#2b2b2b"/>
  <path d="M12 80 L7 95 L19 86Z" fill="#141414" stroke="${GOLD}" stroke-width="1.5"/>
  <path d="M27 87 L31 99 L36 85Z" fill="#141414" stroke="${GOLD}" stroke-width="1.5"/>
  <circle cx="23" cy="74" r="15" fill="#141414" stroke="${GOLD}" stroke-width="2.5"/>
  <g stroke="#a5e65a" stroke-width="2.6" stroke-linecap="round">
    <line x1="14" y1="74" x2="20" y2="80"/><line x1="20" y1="74" x2="14" y2="80"/>
    <line x1="26" y1="74" x2="32" y2="80"/><line x1="32" y1="74" x2="26" y2="80"/>
  </g>
  <path d="M20 64 L26 64 L23 60Z" fill="#c96f7d"/>
  <path d="M21 64 Q20 55 25 56 Q27 58 25 64Z" fill="#e57a8a" stroke="#7a2a36" stroke-width=".8"/>
  <g stroke="#d9b44a" stroke-width="1"><line x1="17" y1="63" x2="2" y2="58"/><line x1="29" y1="63" x2="44" y2="58"/></g>`;

export const SYMBOL_NAMES = Object.keys(SYMBOLS);

// Insert the sprite into the page once.
export function installSymbols() {
  const body = Object.entries(SYMBOLS).map(([k, v]) => `<symbol id="s-${k}" viewBox="0 0 100 100">${v}</symbol>`).join("");
  const div = document.createElement("div");
  div.innerHTML = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>${DEFS}</defs>${body}</svg>`;
  document.body.prepend(div.firstChild);
}

export function symbolSVG(name) {
  return `<svg viewBox="0 0 100 100" class="sym sym-${name}" role="img" aria-label="${name}"><use href="#s-${name}"/></svg>`;
}

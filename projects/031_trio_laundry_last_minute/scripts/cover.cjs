// Export both compositions with node scripts/cover.cjs from this project.
// PLAYWRIGHT_MODULE and CHROMIUM_PATH use the same overrides as the video renderer.
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const project = path.resolve(__dirname, '..');
const original = path.resolve(project, '../025_whale_png_motion_lab/assets/whale-pet-front.png');

function composition(width, image) {
  const compact = width === 1440;
  const washerX = compact ? 96 : 162;
  const washerY = compact ? 352 : 330;
  const washerScale = compact ? 0.91 : 1;
  const characterHeight = compact ? 863 : 957;
  const characterWidth = characterHeight * 368 / 420;
  const characterX = compact ? 671 : 1009;
  const characterY = compact ? 172 : 90;
  const bowlX = characterX + characterWidth * 0.53;
  const bowlY = characterY + characterHeight * 0.685;
  const ink = '#163950';
  const cloth = [
    '<path fill="#77cfdb" d="M-200,-4 Q-138,-83 -76,-82 Q-11,-91 20,-31 Q-24,11 -48,42 Q-118,103 -193,56 Z"/>',
    '<path fill="#fbae73" d="M18,-148 Q122,-144 178,-57 Q160,-21 119,13 Q66,8 38,-27 Q21,-80 18,-148 Z"/>',
    '<path fill="#faf2cb" d="M-44,-2 Q75,-15 122,37 Q133,94 40,139 Q-53,171 -120,124 Q-81,41 -44,-2 Z"/>',
    '<path fill="#112e52" opacity=".23" d="M-151,34 Q-90,-38 -47,-46 Q-98,17 -112,46 Z M36,79 Q71,37 99,38 Q67,63 59,93 Z"/>'
  ].join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="${width}" height="1080" viewBox="0 0 ${width} 1080">
  <defs>
    <linearGradient id="wall" x2=".75" y2="1" gradientUnits="objectBoundingBox"><stop stop-color="#c4ede9"/><stop offset="1" stop-color="#79c7c5"/></linearGradient>
    <pattern id="tile" width="144" height="107" patternUnits="userSpaceOnUse"><path d="M0 1h144M1 0v107" fill="none" stroke="#f4fff8" stroke-width="5" opacity=".42"/><path d="M0 5h144M5 0v107" fill="none" stroke="#68b7b4" stroke-width="2" opacity=".25"/></pattern>
    <linearGradient id="body" x2="0" y2="1"><stop stop-color="#fffcee"/><stop offset=".64" stop-color="#f0f1df"/><stop offset="1" stop-color="#b5cac3"/></linearGradient>
    <linearGradient id="steel" x2=".8" y2="1"><stop stop-color="#f5f3da"/><stop offset=".23" stop-color="#95b8bb"/><stop offset=".54" stop-color="#e8f5e7"/><stop offset="1" stop-color="#8eb0b4"/></linearGradient>
    <linearGradient id="glass" x1=".13" x2=".83" y2="1"><stop stop-color="#244664"/><stop offset=".56" stop-color="#4c8995"/><stop offset="1" stop-color="#1c4b64"/></linearGradient>
    <linearGradient id="cup" x2="1" y2=".1"><stop stop-color="#f68a4f"/><stop offset=".47" stop-color="#fc6452"/><stop offset="1" stop-color="#d84c3a"/></linearGradient>
    <clipPath id="porthole"><circle r="184"/></clipPath>
  </defs>
  <rect width="100%" height="1080" fill="url(#wall)"/><rect width="100%" height="1080" fill="url(#tile)"/>
  <path fill="#fff7df" opacity=".37" d="M0 0h340L0 606zm475 0h175L71 1080H0V846z"/>
  <path d="M${width*.73} 0H${width}v1080h-${width*.56}z" fill="#ffdb92" opacity=".92"/>
  <path d="M${width*.88} 0h60L${width*.60} 1080h-60z" fill="#fff1b8" opacity=".84"/>
  <g transform="translate(${washerX} ${washerY}) rotate(-2 410 365) scale(${washerScale})" stroke="${ink}" stroke-linejoin="round">
    <rect x="12" y="19" width="815" height="813" rx="35" fill="#33797c" opacity=".42" stroke="none"/>
    <rect width="814" height="808" rx="32" fill="url(#body)" stroke-width="9"/>
    <path d="M29 11H784Q799 11 801 34V122H13V32Q13 15 29 11Z" fill="#e7efe2" stroke="none"/>
    <path d="M6 129H807" stroke="#94aead" stroke-width="5"/>
    <rect x="38" y="34" width="145" height="56" rx="7" fill="#faf9e9" stroke="#a0b8b0" stroke-width="4"/>
    <rect x="59" y="68" width="98" height="8" rx="4" fill="#96a9a4" stroke="none"/>
    <circle cx="260" cy="65" r="42" fill="#a4bebb" stroke="#708b8d" stroke-width="4"/><circle cx="259" cy="62" r="34" fill="url(#steel)" stroke="#f4f8ec" stroke-width="4"/><path d="M260 34v15" stroke="${ink}" stroke-width="5" stroke-linecap="round"/>
    <rect x="340" y="20" width="415" height="93" rx="12" fill="#1c3841" stroke="#b2c5b6" stroke-width="4"/>
    <text x="367" y="81" fill="#d3e6cb" font-size="36" font-weight="700" stroke="none">剩余</text>
    <text x="471" y="91" fill="#ffcf71" font-size="76" font-weight="700" stroke="none">01:00</text>
    <circle cx="780" cy="77" r="7" fill="#72ae81" stroke="none"/>
    <g transform="translate(409 438)">
      <circle cy="5" r="235" fill="#9aaead" stroke="#879f9f" stroke-width="4"/>
      <circle r="232" fill="url(#steel)" stroke="#fafbef" stroke-width="6"/>
      <circle r="199" fill="#476770" stroke="#849d9d" stroke-width="6"/><circle r="187" fill="url(#glass)" stroke="#1d4355" stroke-width="6"/>
      <g clip-path="url(#porthole)" stroke="none">
        <g transform="rotate(-15)">${cloth}</g>
        <path d="M-219 85 Q-131 35 -50 61 T106 66 Q157 52 208 29V210H-219Z" fill="#afdeda" opacity=".6"/>
        <path d="M-184 54q73-39 145-4t152 3q45-24 85-25" fill="none" stroke="#dbf4e9" stroke-width="6" opacity=".87"/>
        <path d="M-180 -162h111L-179 83h-62ZM-42 -192h38L-153 126h-35Z" fill="#f6f5d9" opacity=".29"/>
        <path d="M-118 -115q68-52 146-40" fill="none" stroke="#fff9dc" stroke-width="10" stroke-linecap="round" opacity=".75"/>
      </g>
      <path d="M162 -119 Q223 -61 198 45" fill="none" stroke="#68827e" stroke-width="22" stroke-linecap="round"/>
    </g>
    <path d="M52 715H305m-253 17h190" stroke="#a0b5ad" stroke-width="8" stroke-linecap="round"/>
  </g>
  <g transform="translate(${compact?64:100} ${compact?62:44}) rotate(-3)">
    <path d="M2 24H${compact?731:966}l-28 192H9l18-83Z" fill="#ffda71" stroke="${ink}" stroke-width="5" stroke-linejoin="round"/>
    <path d="M-13 10H${compact?715:949}l-23 184H-7l18-83Z" fill="#fff9e5" stroke="${ink}" stroke-width="7" stroke-linejoin="round"/>
    <text x="25" y="${compact?148:150}" fill="${ink}" font-size="${compact?110:143}" font-weight="700">面都吃完了！</text>
  </g>
  <g transform="translate(${characterX} ${characterY})">
    <image href="data:image/png;base64,${image}" xlink:href="data:image/png;base64,${image}" x="0" y="0" width="${characterWidth}" height="${characterHeight}" preserveAspectRatio="xMidYMid meet"/>
  </g>
  <g transform="translate(${bowlX} ${bowlY}) rotate(-6) scale(${compact?.92:1.02})" stroke="${ink}" stroke-linejoin="round">
    <path d="M-167 -31q23 144 66 165q100 35 196-9q43-41 69-155Z" fill="url(#cup)" stroke-width="7"/>
    <path d="M-143 40q63 27 120 22m-97-5q37 13 69 16m167-28 37-14" stroke="#ffdd9d" stroke-width="5" fill="none" stroke-linecap="round"/>
    <path d="M-157 -23q130 61 309 0" fill="none" stroke="#ffcb78" stroke-width="9"/>
    <ellipse cy="-32" rx="168" ry="55" fill="#fff7df" stroke-width="7"/>
    <ellipse cy="-32" rx="146" ry="40" fill="#e9c489" stroke="none"/>
    <path d="M-125 -22q20-46 121-38q85 5 119 29q-5 25-135 27q-67 1-105-18z" fill="#f9e6b9" stroke="none"/>
    <path d="M-84 -15q14-14 27-7t21-4t21 0m32-14 9 4m12 5 5-2" fill="none" stroke="#d49138" stroke-width="5" stroke-linecap="round"/>
    <path d="M19 -17 25 -22m39-2 6-3" stroke="#65925c" stroke-width="7"/>
    <path d="M47 -40 150 -177m-89 143 125-124" stroke="#8e522f" stroke-width="9" stroke-linecap="round"/>
    <path d="M49 -40 150 -177m-88 143 125-124" stroke="#f9c67e" stroke-width="4" stroke-linecap="round"/>
    <text x="0" y="105" text-anchor="middle" font-size="60" font-weight="700" fill="#fff4d7" stroke="none">泡面</text>
  </g></svg>`;
}

async function main() {
  const png = (await fs.readFile(original)).toString('base64');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  try {
    const page = await browser.newPage();
    for (const width of [1920, 1440]) {
      await page.setViewportSize({width, height:1080});
      await page.setContent('<style>body{margin:0}svg{display:block;font-family:"Noto Sans CJK SC",sans-serif}</style>'+composition(width,png));
      await page.evaluate(() => document.fonts.ready);
      const name = width === 1920 ? 'laundry_cover.jpg' : 'laundry_cover_4x3.jpg';
      await page.screenshot({path:path.join(project, 'delivery', name), type:'jpeg', quality:94});
    }
  } finally {
    await browser.close();
  }
}
main().catch(err => {console.error(err);process.exitCode=1});

#!/usr/bin/env node
/**
 * Generate gallery.html from captures directory tree.
 * Scans tmp/visual-audit-2026-05-25/captures/ at runtime.
 */
import { readdirSync, statSync, writeFileSync } from 'fs';
import { join, relative } from 'path';

const CAPTURES_DIR = join(import.meta.dirname, '../tmp/visual-audit-2026-05-25/captures');
const OUTPUT = join(import.meta.dirname, '../tmp/visual-audit-2026-05-25/gallery.html');

// Scan directory tree
const captures = [];
for (const vp of readdirSync(CAPTURES_DIR)) {
  const vpDir = join(CAPTURES_DIR, vp);
  if (!statSync(vpDir).isDirectory()) continue;
  for (const combo of readdirSync(vpDir)) {
    const comboDir = join(vpDir, combo);
    if (!statSync(comboDir).isDirectory()) continue;
    const [tenant, theme] = combo.split('-');
    for (const file of readdirSync(comboDir)) {
      if (!file.endsWith('.png')) continue;
      const slug = file.replace('.png', '');
      captures.push({ viewport: vp, tenant, theme, slug, path: `captures/${vp}/${combo}/${file}` });
    }
  }
}

const routes = [...new Set(captures.map(c => c.slug))].sort();
const timestamp = new Date().toISOString();

const html = `<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Visual Parity Capture Gallery — ${timestamp.slice(0,10)}</title>
<style>
:root{--bg:#fafafa;--paper:#fff;--paper-2:#f5f5f7;--ink:#1d1d1f;--ink-2:#424245;--muted:#86868b;--line:#d2d2d7;--line-soft:#e5e5ea;--accent:#007a78;--accent-soft:#d0eeed;--r:10px;--depth:0 4px 16px rgba(0,0,0,.06)}
[data-theme="dark"]{--bg:#0d0d0f;--paper:#161618;--paper-2:#1c1c1e;--ink:#f5f5f7;--ink-2:#c7c7cc;--muted:#8e8e93;--line:#2c2c2e;--line-soft:#232325;--accent-soft:#0d3030;--depth:0 4px 16px rgba(0,0,0,.5)}
*{box-sizing:border-box;margin:0}
body{font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Helvetica Neue",system-ui,sans-serif;font-size:14px;line-height:1.5;color:var(--ink);background:var(--bg);-webkit-font-smoothing:antialiased}
.shell{max-width:1400px;margin:0 auto;padding:32px 24px}
.meta-bar{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-bottom:24px;font-size:13px;color:var(--muted)}
.meta-bar span{padding:4px 10px;background:var(--paper);border:1px solid var(--line-soft);border-radius:999px}
.filters{display:flex;gap:10px;flex-wrap:wrap;align-items:center;padding:16px 20px;background:var(--paper);border:1px solid var(--line-soft);border-radius:var(--r);margin-bottom:24px;box-shadow:var(--depth)}
.filters label{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin-right:4px}
.filters select,.filters button{font:inherit;font-size:13px;padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--paper-2);color:var(--ink);cursor:pointer}
.filters button.active{background:var(--accent);color:#fff;border-color:var(--accent)}
.chip{display:inline-block;padding:4px 10px;border:1px solid var(--line);border-radius:999px;font-size:12px;cursor:pointer;transition:all .15s}
.chip.active{background:var(--accent);color:#fff;border-color:var(--accent)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px}
.tile{background:var(--paper);border:1px solid var(--line-soft);border-radius:var(--r);overflow:hidden;cursor:pointer;transition:transform .15s,box-shadow .15s}
.tile:hover{transform:translateY(-2px);box-shadow:var(--depth)}
.tile img{width:100%;height:200px;object-fit:cover;object-position:top;border-bottom:1px solid var(--line-soft)}
.tile .info{padding:10px 14px;font-size:12px;color:var(--ink-2)}
.tile .info strong{color:var(--ink);font-size:13px;display:block;margin-bottom:2px}
.lightbox{position:fixed;inset:0;background:rgba(0,0,0,.85);display:none;align-items:center;justify-content:center;z-index:1000;padding:24px}
.lightbox.open{display:flex}
.lightbox img{max-width:95vw;max-height:90vh;border-radius:8px;box-shadow:0 8px 40px rgba(0,0,0,.5)}
.lightbox .caption{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);color:#fff;font-size:14px;background:rgba(0,0,0,.6);padding:8px 16px;border-radius:999px}
.lightbox .close{position:fixed;top:20px;right:24px;color:#fff;font-size:24px;cursor:pointer;background:rgba(0,0,0,.4);border-radius:50%;width:40px;height:40px;display:flex;align-items:center;justify-content:center}
.theme-toggle{position:fixed;top:16px;right:16px;background:var(--paper);border:1px solid var(--line);border-radius:999px;padding:6px 12px;cursor:pointer;font-size:12px;color:var(--ink-2);z-index:100}
</style>
</head>
<body>
<button class="theme-toggle" onclick="document.documentElement.setAttribute('data-theme',document.documentElement.getAttribute('data-theme')==='dark'?'light':'dark')">Theme</button>
<div class="shell">
<h1 style="font-size:28px;font-weight:700;letter-spacing:-.02em;margin-bottom:8px">Visual Parity Capture Gallery</h1>
<div class="meta-bar">
<span>Total: ${captures.length} captures</span>
<span>Routes: ${routes.length}</span>
<span>Captured: ${timestamp}</span>
<span>Errors: ${648 - captures.length}</span>
</div>
<div class="filters">
<label>Route</label>
<select id="f-route"><option value="">All (${routes.length})</option>${routes.map(r=>`<option value="${r}">${r}</option>`).join('')}</select>
<label>Tenant</label>
<span class="chip active" data-filter="tenant" data-val="">All</span>
<span class="chip" data-filter="tenant" data-val="frt">frt</span>
<span class="chip" data-filter="tenant" data-val="fptshop">fptshop</span>
<span class="chip" data-filter="tenant" data-val="longchau">longchau</span>
<label>Theme</label>
<span class="chip active" data-filter="theme" data-val="">All</span>
<span class="chip" data-filter="theme" data-val="light">light</span>
<span class="chip" data-filter="theme" data-val="dark">dark</span>
<label>Viewport</label>
<span class="chip active" data-filter="viewport" data-val="">All</span>
<span class="chip" data-filter="viewport" data-val="mobile">mobile</span>
<span class="chip" data-filter="viewport" data-val="tablet">tablet</span>
<span class="chip" data-filter="viewport" data-val="desktop">desktop</span>
<span class="chip" data-filter="viewport" data-val="wide">wide</span>
</div>
<div class="grid" id="grid"></div>
</div>
<div class="lightbox" id="lb"><div class="close" id="lb-close">&times;</div><img id="lb-img" src=""/><div class="caption" id="lb-cap"></div></div>
<script>
const D=${JSON.stringify(captures)};
const state={route:'',tenant:'',theme:'',viewport:''};
let idx=0,filtered=D;
function render(){
filtered=D.filter(c=>(!state.route||c.slug===state.route)&&(!state.tenant||c.tenant===state.tenant)&&(!state.theme||c.theme===state.theme)&&(!state.viewport||c.viewport===state.viewport));
const g=document.getElementById('grid');
g.innerHTML=filtered.map((c,i)=>'<div class="tile" data-i="'+i+'"><img src="'+c.path+'" loading="lazy" alt="'+c.slug+'"/><div class="info"><strong>'+c.slug+'</strong>'+c.tenant+' · '+c.theme+' · '+c.viewport+'</div></div>').join('');
}
document.getElementById('f-route').onchange=e=>{state.route=e.target.value;render()};
document.querySelectorAll('.chip').forEach(el=>{el.onclick=()=>{const f=el.dataset.filter,v=el.dataset.val;state[f]=v;document.querySelectorAll('.chip[data-filter="'+f+'"]').forEach(c=>c.classList.remove('active'));el.classList.add('active');render()}});
const lb=document.getElementById('lb'),lbImg=document.getElementById('lb-img'),lbCap=document.getElementById('lb-cap');
document.getElementById('grid').onclick=e=>{const t=e.target.closest('.tile');if(!t)return;idx=+t.dataset.i;show()};
function show(){const c=filtered[idx];if(!c)return;lbImg.src=c.path;lbCap.textContent=c.slug+' — '+c.tenant+'/'+c.theme+'/'+c.viewport;lb.classList.add('open')}
document.getElementById('lb-close').onclick=()=>lb.classList.remove('open');
lb.onclick=e=>{if(e.target===lb)lb.classList.remove('open')};
document.onkeydown=e=>{if(!lb.classList.contains('open'))return;if(e.key==='Escape')lb.classList.remove('open');if(e.key==='ArrowRight'){idx=(idx+1)%filtered.length;show()}if(e.key==='ArrowLeft'){idx=(idx-1+filtered.length)%filtered.length;show()}};
render();
</script>
</body>
</html>`;

writeFileSync(OUTPUT, html);
console.log(`Gallery generated: ${OUTPUT}`);
console.log(`Total captures: ${captures.length}`);
console.log(`Routes: ${routes.length}`);

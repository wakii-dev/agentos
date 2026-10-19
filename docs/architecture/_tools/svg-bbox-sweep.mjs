// Headless-Chromium QA for the inline SVGs of an HTML doc: real getBBox() per <text> → overflow out of its box, outside the viewBox,
// text/text overlap, and <path class=edge> crossing a box or a text. Uses Playwright from services/ui-v2 (run from repo root):
//   node docs/architecture/_tools/svg-bbox-sweep.mjs docs/architecture/v3-digital-workforce-architecture.html [more.html]
// Only SVGs whose aria-label matches /D0|Hierarchy|overview|toàn cảnh/ are swept; pass SWEEP_ALL=1 to sweep every SVG.
const { chromium } = await import(new URL('../../../services/ui-v2/node_modules/playwright/index.mjs', import.meta.url).href);
const files = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
for (const f of files) {
  await page.goto('file://' + (f.startsWith('/') ? f : process.cwd() + '/' + f));
  if (process.env.SWEEP_ALL) await page.evaluate(() => { window.__all = true; });
  const r = await page.evaluate(() => {
    const svgs = [...document.querySelectorAll('svg')].filter(s => window.__all || /D0|Hierarchy|toàn cảnh|overview/i.test(s.getAttribute('aria-label')||''));
    return svgs.map(svg => {
      const vbA=svg.getAttribute('viewBox').split(/\s+/).map(Number); const vb={x:vbA[0],y:vbA[1],width:vbA[2],height:vbA[3]};
      const inv = svg.getScreenCTM().inverse();
      const rects = [...svg.querySelectorAll('rect')].filter(r => /box|chip-bg|lh|selfnote/.test(r.getAttribute('class')||'')).map(r => ({x:+r.getAttribute('x'), y:+r.getAttribute('y'), w:+r.getAttribute('width'), h:+r.getAttribute('height'), cls:r.getAttribute('class')}));
      const texts = [...svg.querySelectorAll('text')];
      const pt=(ctm,x,y)=>{const p=svg.createSVGPoint();p.x=x;p.y=y;return p.matrixTransform(ctm);};
      const bbs = texts.map(t => { const b=t.getBBox(); const tr=t.transform.baseVal.consolidate(); const ctm=tr?tr.matrix:svg.createSVGMatrix(); const c=[pt(ctm,b.x,b.y),pt(ctm,b.x+b.width,b.y),pt(ctm,b.x,b.y+b.height),pt(ctm,b.x+b.width,b.y+b.height)]; const xs=c.map(p=>p.x),ys=c.map(p=>p.y); return {x:Math.min(...xs),y:Math.min(...ys),x2:Math.max(...xs),y2:Math.max(...ys),s:t.textContent.slice(0,70),cls:t.getAttribute('class')||''};});
      const out={name:svg.getAttribute('aria-label'),texts:texts.length,overflow:[],outside:[],overlap:[],pathCross:[]};
      for (const b of bbs){ if(b.x<vb.x-0.5||b.y<vb.y-0.5||b.x2>vb.x+vb.width+0.5||b.y2>vb.y+vb.height+0.5) out.outside.push(b.s);
        const cx=(b.x+b.x2)/2, cy=(b.y+b.y2)/2; const inside=rects.filter(r=>cx>=r.x&&cx<=r.x+r.w&&cy>=r.y&&cy<=r.y+r.h).sort((a,b)=>a.w*a.h-b.w*b.h)[0];
        if(inside&&(b.x<inside.x-1||b.x2>inside.x+inside.w+1||b.y2>inside.y+inside.h+1||b.y<inside.y-1)) out.overflow.push({s:b.s,over:Math.round(Math.max(b.x2-(inside.x+inside.w),inside.x-b.x,b.y2-(inside.y+inside.h),inside.y-b.y)),cls:inside.cls});}
      for(let i=0;i<bbs.length;i++)for(let j=i+1;j<bbs.length;j++){const a=bbs[i],b=bbs[j]; if(a.x<b.x2-1&&b.x<a.x2-1&&a.y<b.y2-1&&b.y<a.y2-1) out.overlap.push([a.s,b.s]);}
      for(const p of svg.querySelectorAll('path.edge')){const L=p.getTotalLength();for(let d=3;d<L-3;d+=3){const q=p.getPointAtLength(d);let hit=null;for(const r of rects){if(!/^box /.test(r.cls))continue;if(q.x>r.x+1&&q.x<r.x+r.w-1&&q.y>r.y+1&&q.y<r.y+r.h-1){hit=r;break;}} if(hit){out.pathCross.push(p.getAttribute('d').slice(0,40)+' @ '+Math.round(q.x)+','+Math.round(q.y));break;}}
        // arrow over text
        for(let d=3;d<L-3;d+=3){const q=p.getPointAtLength(d);const t=bbs.find(b=>q.x>b.x&&q.x<b.x2&&q.y>b.y&&q.y<b.y2); if(t){ if(/badge/.test(t.cls||'')){ /* a badge may sit on its own line: ignore if this path passes within 1u of the badge centre */ const cx=(t.x+t.x2)/2, cy=(t.y+t.y2)/2; let own=false; for(let e=0;e<L;e+=1){const r=p.getPointAtLength(e); if(Math.hypot(r.x-cx,r.y-cy)<1.2){own=true;break;}} if(own) continue; } out.pathCross.push('over text: '+t.s);break;}}}
      return out;});
  });
  console.log('##', f.split('/').pop()); for (const o of r) console.log(JSON.stringify({name:o.name,texts:o.texts,overflow:o.overflow,outside:o.outside.slice(0,5),nOutside:o.outside.length,overlap:o.overlap.slice(0,8),nOverlap:o.overlap.length,pathCross:o.pathCross.slice(0,8)}));
}
await browser.close();

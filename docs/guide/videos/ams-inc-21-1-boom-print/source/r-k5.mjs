// INC-21.1 main flow on test ticket FADS-52079: ask → confirm → result → run page.
const hideBug = (page) => page.evaluate(() => { for (const b of document.querySelectorAll('button')) if (b.innerText.trim() === 'Báo lỗi') { let e = b; while (e && getComputedStyle(e).position !== 'fixed') e = e.parentElement; (e || b).style.display = 'none'; } }).catch(() => {});
const rect = (loc) => loc.evaluate((el) => {
  let r = el.getBoundingClientRect(); let L = r.left, T = r.top, R = r.right, B = r.bottom;
  for (let a = el.parentElement; a; a = a.parentElement) { const s = getComputedStyle(a); if (/(auto|scroll|hidden)/.test(s.overflow + s.overflowX + s.overflowY)) { const q = a.getBoundingClientRect(); L = Math.max(L, q.left); T = Math.max(T, q.top); R = Math.min(R, q.right); B = Math.min(B, q.bottom); } }
  L = Math.max(L, 0); T = Math.max(T, 0); R = Math.min(R, innerWidth); B = Math.min(B, innerHeight);
  return { cx: +((L + R) / 2 / innerWidth * 100).toFixed(2), cy: +((T + B) / 2 / innerHeight * 100).toFixed(2), w: +((R - L) / innerWidth * 100).toFixed(2), h: +((B - T) / innerHeight * 100).toFixed(2) };
});
export default async ({ page, pause, click, type, mark, moveTo }) => {
  const hl = async (label, loc) => { try { const b = await rect(loc); mark('box:' + label); console.log('BOX', label, JSON.stringify(b)); } catch (e) { console.log('NOBOX', label); } };
  await page.goto('https://ci-agentos.frt.vn/kb-chat'); await pause(4000); await hideBug(page);
  mark('chat');
  const nq = page.getByRole('button', { name: 'Câu hỏi mới' });
  if (await nq.count()) { await hl('newq', nq); await pause(1200); await click(nq); await pause(1500); await hideBug(page); }
  const ta = page.locator('textarea').last();
  await hl('input', ta);
  await type(ta, 'FADS-52082 shop báo in boom giá ra trắng', 55); await pause(900);
  await page.keyboard.press('Enter'); mark('sent');
  const ok = page.getByRole('button', { name: 'Đồng ý' });
  for (let i = 0; i < 60; i++) { await pause(1000); if (await ok.count()) break; }
  await pause(1500); await hideBug(page);
  const conf = ok.last().locator('xpath=ancestor::*[.//*[contains(normalize-space(.),"Xác nhận")]][1]');
  await hl('confirm', conf); await pause(4000);
  await hl('agree', ok.last()); await pause(800); await click(ok.last()); mark('agreed');
  let t = ''; for (let i = 0; i < 90; i++) { await pause(2000); t = await page.innerText('main'); if (/Kết quả kiểm từng SKU/.test(t) && /Chờ duyệt|Kết luận/.test(t.slice(t.lastIndexOf('Kết quả kiểm từng SKU')))) break; }
  await pause(6000); await hideBug(page); mark('done');
  for (let i = 0; i < 40; i++) { const x = await page.innerText('main'); if (/Xem và duyệt/.test(x.slice(x.lastIndexOf('Kết quả kiểm từng SKU')))) break; await pause(2000); }
  const rv = page.getByRole('button', { name: 'Xem và duyệt' }).last();
  await rv.evaluate(e => e.scrollIntoView({ block: 'center' })); await pause(1500); await hl('review', rv); await pause(2500);
  await click(rv); await pause(3500); mark('dialog');
  const dlg = page.locator('[role=dialog]').last(); await hl('dialog', dlg); await pause(3000);
  for (const re of [/Thông tin ticket/, /Tệp sẽ đính kèm|jira_add_attachment/, /jira_add_comment/, /jira_update_issue/]) {
    const el = dlg.getByText(re).first(); if (await el.count()) { await el.evaluate(e => e.scrollIntoView({ block: 'center' })); await pause(1200); await hl('sec:' + re.source.slice(0, 18), el); await pause(3500); }
  }
  const okd = dlg.getByRole('button', { name: /Đồng ý duyệt/ }); if (await okd.count()) { await moveTo(okd); await hl('approve', okd); await pause(3500); }
  mark('fin');
};

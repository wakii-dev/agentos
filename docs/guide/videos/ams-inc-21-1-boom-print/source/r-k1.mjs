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
  await type(ta, 'FADS-52079 shop báo không in được boom giá', 55); await pause(900);
  await page.keyboard.press('Enter'); mark('sent');
  const ok = page.getByRole('button', { name: 'Đồng ý' });
  for (let i = 0; i < 60; i++) { await pause(1000); if (await ok.count()) break; }
  await pause(1500); await hideBug(page);
  const conf = ok.last().locator('xpath=ancestor::*[.//*[contains(normalize-space(.),"Xác nhận")]][1]');
  await hl('confirm', conf); await pause(4000);
  await hl('agree', ok.last()); await pause(800); await click(ok.last()); mark('agreed');
  let t = ''; for (let i = 0; i < 90; i++) { await pause(2000); t = await page.innerText('main'); if (/Kết quả kiểm từng SKU/.test(t) && /Chờ duyệt|Kết luận/.test(t.slice(t.lastIndexOf('Kết quả kiểm từng SKU')))) break; }
  await pause(4000); await hideBug(page); mark('done');
  console.log('RESULT_TEXT', t.slice(t.lastIndexOf('Đồng ý')).slice(0, 3000).replace(/\n/g, ' ⏎ '));
  const verdict = page.getByText(/Kết luận/).last();
  await verdict.evaluate(e => e.scrollIntoView({ block: 'center' })); await pause(1500);
  await hl('verdict', verdict); await pause(5000);
  const more = page.getByRole('button', { name: /Xem thêm|Xem đủ|Mở rộng/ }).last();
  if (await more.count()) { await hl('more', more); await click(more); await pause(2000); }
  const table = page.locator('main table').last();
  if (await table.count()) { await table.evaluate(e => e.scrollIntoView({ block: 'center' })); await pause(1500); await hl('table', table); await pause(6000);
    await table.evaluate(e => { const s = e.closest('[class*=overflow]') || e.parentElement; s.scrollLeft = s.scrollWidth; }); await pause(4000); mark('table-right'); }
  const runLink = page.getByRole('link', { name: 'Xem lượt chạy' }).last().or(page.getByRole('button', { name: 'Xem lượt chạy' }).last());
  await runLink.evaluate(e => e.scrollIntoView({ block: 'center' })); await pause(1500);
  await hl('runlink', runLink); await pause(1500);
  await click(runLink); mark('runpage');
  for (let i = 0; i < 30; i++) { await pause(1000); const x = await page.innerText('main').catch(() => ''); if (/Tóm tắt|Nhật ký/.test(x) && !/Đang tải/.test(x)) break; }
  await pause(3000); await hideBug(page); console.log('RUNURL', page.url());
  console.log('RUN_TEXT', (await page.innerText('main')).slice(0, 1500).replace(/\n/g, ' ⏎ '));
  await hl('status', page.getByText(/Hoàn thành|Thành công/).first()); await pause(4000);
  await page.mouse.wheel(0, 600); await pause(3000); mark('fin');
};

// Variant: ticket without shop/SKU → assistant asks in a form; stop before running.
const hideBug = (page) => page.evaluate(() => { for (const b of document.querySelectorAll('button')) if (b.innerText.trim() === 'Báo lỗi') { let e = b; while (e && getComputedStyle(e).position !== 'fixed') e = e.parentElement; (e || b).style.display = 'none'; } }).catch(() => {});
const rect = (loc) => loc.evaluate((el) => { const r = el.getBoundingClientRect(); return { cx: +((r.left + r.right) / 2 / innerWidth * 100).toFixed(2), cy: +((r.top + r.bottom) / 2 / innerHeight * 100).toFixed(2), w: +(r.width / innerWidth * 100).toFixed(2), h: +(r.height / innerHeight * 100).toFixed(2) }; });
export default async ({ page, pause, click, type, mark }) => {
  const hl = async (label, loc) => { try { const b = await rect(loc); mark('box:' + label); console.log('BOX', label, JSON.stringify(b)); } catch { console.log('NOBOX', label); } };
  await page.goto('https://ci-agentos.frt.vn/kb-chat'); await pause(4000); await hideBug(page);
  const nq = page.getByRole('button', { name: 'Câu hỏi mới' });
  if (await nq.count()) { await click(nq); await pause(1500); await hideBug(page); }
  mark('chat');
  const ta = page.locator('textarea').last(); await hl('input', ta);
  await type(ta, 'FADS-33283 shop báo không in được boom giá', 55); await pause(900);
  await page.keyboard.press('Enter'); mark('sent');
  const cont = page.getByRole('button', { name: 'Tiếp tục' });
  for (let i = 0; i < 60; i++) { await pause(1000); if (await cont.count()) break; }
  await pause(2000); await hideBug(page);
  const form = cont.last().locator('xpath=ancestor::form[1] | ancestor::*[.//input][2]').first();
  await form.evaluate(e => e.scrollIntoView({ block: 'center' })).catch(() => {}); await pause(1200);
  await hl('form', form); await pause(6000);
  const shop = page.getByLabel(/Mã shop/).last(); const sku = page.getByLabel(/mã sản phẩm|SKU/i).last();
  if (await shop.count()) { await type(shop, '30258', 120); await pause(900); mark('shop'); }
  if (await sku.count()) { await type(sku, '00923433', 90); await pause(900); mark('sku'); }
  await hl('filled', form); await pause(1500);
  await hl('continue', cont.last()); await page.mouse.move(0, 0); const bb = await cont.last().boundingBox(); if (bb) await page.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2, { steps: 30 }); await pause(3500); mark('hover');
  console.log('FORM_TEXT', (await page.innerText('main')).slice(-1200).replace(/\n/g, ' ⏎ '));
  mark('fin');
};

// Approver (AMS) opens the transfer request for FADS-52082 and reviews what will be written — does NOT decide.
const rect = (loc) => loc.evaluate((el) => { const r = el.getBoundingClientRect(); return { cx: +((r.left + r.right) / 2 / innerWidth * 100).toFixed(2), cy: +((r.top + r.bottom) / 2 / innerHeight * 100).toFixed(2), w: +(r.width / innerWidth * 100).toFixed(2), h: +(r.height / innerHeight * 100).toFixed(2) }; });
export default async ({ page, pause, click, mark, moveTo }) => {
  const hl = async (label, loc) => { try { const b = await rect(loc); mark('box:' + label); console.log('BOX', label, JSON.stringify(b)); } catch { console.log('NOBOX', label); } };
  await page.goto('https://ci-agentos.frt.vn/approvals'); await pause(5000); mark('list');
  const rows = page.getByRole('button', { name: /FADS-52082/ }); const n = await rows.count(); let target = null;
  for (let i = 0; i < n; i++) { await rows.nth(i).click(); await pause(2500); const d = page.locator('[role=dialog]').last();
    if (/jira_add_attachment/.test(await d.innerText())) { target = i; await page.keyboard.press('Escape'); await pause(1200); break; }
    await page.keyboard.press('Escape'); await pause(1200); }
  console.log('TARGET', target);
  const row = rows.nth(target ?? 0); await row.scrollIntoViewIfNeeded(); await hl('row', row); await pause(1500);
  await click(row); await pause(3000); mark('open');
  const dlg = page.locator('[role=dialog]').last(); await hl('dialog', dlg); await pause(3500);
  for (const re of [/Thông tin ticket/, /jira_add_attachment|Tệp sẽ đính kèm/, /jira_add_comment/, /jira_update_issue/]) {
    const el = dlg.getByText(re).first(); if (await el.count()) { await el.evaluate(e => e.scrollIntoView({ block: 'center' })); await pause(1200); await hl('sec:' + re.source.slice(0, 20), el); await pause(3500); }
  }
  const ok = dlg.getByRole('button', { name: 'Đồng ý duyệt' }); if (await ok.count()) { await moveTo(ok); await hl('approve', ok); await pause(3000); }
  mark('fin');
};

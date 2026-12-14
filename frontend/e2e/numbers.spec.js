// Typing a number on the confirm screen: commas, Indian-script digits and units are understood,
// and text that isn't a number keeps the box open instead of wiping the value.
const { test, expect } = require('@playwright/test');

// Demo worker (Hindi), one recording: demo sample 1 is complete, weight 7.2 kg.
async function openDraft(page) {
  await page.goto('/app?demo=worker-hi');
  await expect(page.locator('#s-home')).toHaveClass(/\bon\b/);
  if (await page.locator('#guide').isVisible()) {
    await page.click('#g-skip');
    await page.click('#g-next');
  }
  await page.click('#b-mic');
  await expect(page.locator('#s-rec')).toHaveClass(/\bon\b/);
  await page.waitForTimeout(1000);
  await page.click('#b-stop');
  await expect(page.locator('#s-confirm')).toHaveClass(/\bon\b/, { timeout: 15_000 });
}

const weightRow = (page) => page.locator('#rows [data-f="weight_kg"]');

async function typeWeight(page, text) {
  await weightRow(page).locator('.v').click();
  const box = weightRow(page).locator('input');
  await box.fill(text);
  await box.press('Enter');
}

for (const typed of ['8,6', '८.६', '8.6 kg']) {
  test(`typing "${typed}" as the weight saves 8.6`, async ({ page }) => {
    await openDraft(page);
    await typeWeight(page, typed);
    await expect(weightRow(page).locator('.v')).toContainText('8.6');
    await page.click('#b-yes');
    await expect(page.locator('#s-visits')).toHaveClass(/\bon\b/);
    const saved = await (await page.request.get('/api/visits')).json();   // same session cookie as the page
    expect(saved.map((v) => v.weight_kg)).toEqual([8.6]);
  });
}

test('text that is not a number keeps the box open, the old weight, and yes locked', async ({ page }) => {
  await openDraft(page);
  await typeWeight(page, 'abc');
  await expect(weightRow(page).locator('.numerr')).toHaveText('कृपया एक संख्या लिखें');
  await expect(weightRow(page).locator('input')).toBeVisible();
  await expect(page.locator('#b-yes')).toBeDisabled();
  expect(await page.evaluate(() => cur.record.weight_kg)).toBe(7.2);   // not wiped to null

  const box = weightRow(page).locator('input');
  await box.fill('8.6');
  await box.press('Enter');
  await expect(weightRow(page).locator('.numerr')).toHaveCount(0);
  await expect(weightRow(page).locator('.v')).toContainText('8.6');
  await expect(page.locator('#b-yes')).toBeEnabled();
});

test('parseNumber reads digits in every script the app speaks', async ({ page }) => {
  await page.goto('/app');
  const got = await page.evaluate(() => ['8,6', '८.६', '೮.೬', '௮.௬', '౮.౬', '৮.৬', '8.6 kg', ' 8.6', '74 सेमी', '18 महीने',
                                         'abc', '7 kg 200 g', ''].map(parseNumber));
  expect(got).toEqual([8.6, 8.6, 8.6, 8.6, 8.6, 8.6, 8.6, 8.6, 74, 18, null, null, null]);
});

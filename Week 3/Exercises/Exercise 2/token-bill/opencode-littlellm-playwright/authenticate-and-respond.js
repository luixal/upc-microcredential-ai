const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ headless: false });
  const context = await browser.newContext();
  const page = await context.newPage();

  page.on('console', msg => console.log(`PAGE LOG: ${msg.text()}`));

  await page.goto('https://campus.upcschool.upc.edu/activitat/PLYpZQXaR1lnrojqe5db0mDGJ7y4ro/forums/JeWQDO4qYabVnj5zX95736kPL2EXxp/', { waitUntil: 'networkidle' });

  if (page.url().includes('login.fpc.upc.edu/sso/login')) {
    console.log('On SSO login page.');

    await page.waitForSelector('input[name="usuari"]');
    await page.waitForSelector('input[name="password"]');

    await page.fill('input[name="usuari"]', process.env.MOODLE_USERNAME);
    await page.fill('input[name="password"]', process.env.MOODLE_PASSWORD);

    await Promise.all([
      page.waitForNavigation({ waitUntil: 'networkidle' }),
      page.click('div.boto_envia'),
    ]);
  }

  console.log('Logged in, current URL:', page.url());

  // FIRST COMMENT
  await page.waitForSelector('div.reply a.linkIntern', { timeout: 60000 });
  await page.click('div.reply a.linkIntern');
  await page.waitForSelector('#colorbox', { timeout: 60000 });
  let popupIframeHandle = await page.waitForSelector('#cboxLoadedContent iframe.cboxIframe', { timeout: 60000 });
  let popupFrame = await popupIframeHandle.contentFrame();
  await popupFrame.waitForLoadState('domcontentloaded');
  let textIframeHandle = await popupFrame.waitForSelector('iframe#text_ifr', { timeout: 60000 });
  let textFrame = await textIframeHandle.contentFrame();
  await textFrame.waitForSelector('#tinymce', { timeout: 60000 });
  await textFrame.evaluate(() => {
    document.getElementById('tinymce').innerHTML = 'Hi from my browser agent!';
  });
  await popupFrame.click('.boto_envia.button.great.right');
  await page.waitForTimeout(5000);

  // SECOND COMMENT
  await page.waitForSelector('div.reply a.linkIntern', { timeout: 60000 });
  await page.click('div.reply a.linkIntern');
  await page.waitForSelector('#colorbox', { timeout: 60000 });
  popupIframeHandle = await page.waitForSelector('#cboxLoadedContent iframe.cboxIframe', { timeout: 60000 });
  popupFrame = await popupIframeHandle.contentFrame();
  await popupFrame.waitForLoadState('domcontentloaded');
  textIframeHandle = await popupFrame.waitForSelector('iframe#text_ifr', { timeout: 60000 });
  textFrame = await textIframeHandle.contentFrame();
  await textFrame.waitForSelector('#tinymce', { timeout: 60000 });
  await textFrame.evaluate(() => {
    document.getElementById('tinymce').innerHTML = 'Hi again from my browser agent ;)';
  });
  await popupFrame.click('.boto_envia.button.great.right');
  await page.waitForTimeout(5000);

  await browser.close();
})();

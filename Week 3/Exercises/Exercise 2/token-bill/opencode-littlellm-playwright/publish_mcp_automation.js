const { mcp } = require('playwright');

(async () => {
  const browser = await mcp.chromium.launch();
  const context = await browser.newContext();
  const page = await context.newPage();

  // Navigate to login page
  await page.goto('https://login.fpc.upc.edu/sso/login/?client_id=campus_school&next=');

  // Fill login form
  await page.fill('input[name="username"]', process.env.MOODLE_USERNAME);
  await page.fill('input[name="password"]', process.env.MOODLE_PASSWORD);
  await page.click('button[type="submit"]');
  await page.waitForNavigation();

  // Navigate to forum
  await page.goto('https://campus.upcschool.upc.edu/activitat/PLYpZQXaR1lnrojqe5db0mDGJ7y4ro/forums/JeWQDO4qYabVnj5zX95736kPL2EXxp/');

  // Click on the first discussion to reply
  await page.click('.discussion-list .discussion a');

  // Click reply button
  await page.click('.reply button');

  // Fill the message textarea
  await page.fill('textarea[data-region="message"]', 'hello from my browser agent');

  // Click post to forum button
  await page.click('button:has-text("Post to forum")');

  // Wait some time if needed
  await page.waitForTimeout(3000);

  await browser.close();
})().catch(console.error);

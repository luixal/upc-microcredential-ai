const { chromium } = require('playwright');

(async () => {
  const browser = await chromium.launch({ headless: false });
  const context = await browser.newContext();
  const page = await context.newPage();

  // Ir a la página de login
  await page.goto('https://campus.upcschool.upc.edu/login/index.php');

  // Rellenar formulario de login
  await page.fill('#username', process.env.MOODLE_USERNAME);
  await page.fill('#password', process.env.MOODLE_PASSWORD);
  await page.click('#loginbtn');

  // Esperar a que la navegación acabe tras login
  await page.waitForNavigation();

  // Ir al foro
  await page.goto('https://campus.upcschool.upc.edu/activitat/PLYpZQXaR1lnrojqe5db0mDGJ7y4ro/forums/JeWQDO4qYabVnj5zX95736kPL2EXxp/');

  // Clic en el primer hilo de la lista (primer post)
  await page.click('.discussion-list .discussion a');

  // Clic para responder
  await page.click('.reply button');

  // Escribir el mensaje
  await page.fill('textarea[data-region="message"]', 'hello from my browser agent');

  // Publicar el mensaje
  await page.click('button:has-text("Post to forum")');

  // Esperar un momento para asegurar que se publica
  await page.waitForTimeout(3000);

  await browser.close();
})();

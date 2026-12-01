const fs=require('node:fs/promises');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
(async()=>{
  const target=path.join(__dirname,'../delivery');await fs.mkdir(target,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined,args:['--allow-file-access-from-files']});
  try {
    const page=await browser.newPage();const url=pathToFileURL(path.join(__dirname,'index.html'));url.searchParams.set('export','1');
    await page.goto(url.href);await page.evaluate(()=>window.motionCardsReady);
    for(const w of [1920,1440]) {
      const jpg=await page.evaluate(width=>{window.foleyCover(width);return document.querySelector('canvas').toDataURL('image/jpeg',.95).split(',')[1];},w);
      await fs.writeFile(path.join(target,w===1920?'foley_cover.jpg':'foley_cover_4x3.jpg'),Buffer.from(jpg,'base64'));
    }
  }finally{await browser.close();}
})().catch(error=>{console.error(error.message);process.exitCode=1;});

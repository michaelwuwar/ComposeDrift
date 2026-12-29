// Optional developer smoke test. Playwright and Edge are never packaged.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const {execFileSync} = require("node:child_process");
const path = require("node:path");
const cwd = path.resolve(__dirname, "..");
(async () => {
  const browser = await chromium.launch({channel:"msedge"});
  try {
    const page = await browser.newPage({viewport:{width:1180,height:760}});
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    const origin = "https://nas.test";
    await page.context().addCookies([{url:origin,name:"X-Csrf-Token",value:"test-token"}]);
    for (const id of ["composedrift","composedrift-arm64"]) {
      await page.unrouteAll();
      await page.route("**/*", async route => {
        const req = route.request();
        const url = new URL(req.url());
        assert.equal(url.origin,origin);
        if (req.method() === "POST") {
          const fmt = url.pathname.split("/").pop();
          assert.equal(url.pathname,"/v2/proxy/"+id+"/api/"+fmt);
          assert.equal(req.headers()["x-csrf-token"],"test-token");
          assert(!req.postData().includes("sentinel123"));
          const body = execFileSync(process.env.PYTHON || "python",["-B","-S","-c",
            "from app.composedrift_server import *; sys.stdout.buffer.write(export(compare(**json.load(sys.stdin.buffer)),sys.argv[1]))",fmt],
            {cwd,input:req.postData()});
          return route.fulfill({body,contentType:{json:"application/json",html:"text/html",csv:"text/csv"}[fmt]});
        }
        if (url.pathname.startsWith("/"+id+"/")) {
          return route.fulfill({path:path.join(cwd,"ui",path.basename(url.pathname.slice(id.length+2)) || "index.html")});
        }
        return route.abort();
      });
      await page.goto(origin+"/"+id+"/");
      await page.click("#privacy");
      assert.equal(await page.locator("dialog h3").count(),5);
      await page.keyboard.press("Escape");
      await page.click("#lang");
      await page.click("#media");
      await page.click("#compare");
      await page.waitForSelector("#results td");
      assert.match(await page.textContent("output"), /0 high risk/);
      await page.click("#backup");
      await page.click("#compare");
      await page.waitForSelector(".risk");
      assert.equal(await page.locator(".risk").count(),3);
      await page.click("#clear");
      await page.fill("#baseline",JSON.stringify({services:{db:{environment:{PASSWORD:"sentinel123"}}}}));
      await page.locator("input[type=file]").last().setInputFiles({name:"target.json",mimeType:"application/json",
        buffer:Buffer.from('{"services":{"db":{"environment":["TOKEN=sentinel123"]}}}')});
      await page.waitForFunction(()=>document.querySelector("#target").value.length>0);
      await page.click("#compare");
      await page.waitForSelector("#results td");
      assert.match(await page.textContent("#results"),/PASSWORD.*TOKEN/);
      for (const fmt of ["json","csv","html"]) {
        const [download] = await Promise.all([page.waitForEvent("download"),page.click("[data-f="+fmt+"]")]);
        assert.equal(download.suggestedFilename(),"ComposeDrift."+fmt);
        const body = fs.readFileSync(await download.path(),"utf8");
        assert(body.includes("TOKEN") && body.includes("PASSWORD") && !body.includes("sentinel123"));
      }
      await page.fill("#target","bad");
      assert(await page.isHidden("#downloads"));
      await page.click("#compare");
      assert.match(await page.textContent("output"),/Check both/);
      assert.deepEqual(errors,[]);
      console.log("PASS Edge",id);
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});

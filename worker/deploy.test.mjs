import { test } from "node:test";
import assert from "node:assert/strict";
import { deploy } from "./deploy.mjs";

const env = { CLOUDFLARE_API_TOKEN:"fixture", CLOUDFLARE_ACCOUNT_ID:"example",
  REVIEWKIT_D1_ID:"database", BUDGET_RESET_UTC:"19T01:04:55Z" };

test("deploys once, preserves bindings and rejects drift before another upload", async () => {
  const settings = { compatibility_date:"2026-01-01", compatibility_flags:[], logpush:false, bindings:[
    {name:"DB", type:"d1", id:"database"},
    {name:"BUDGET_RESET_UTC", type:"plain_text", text:"19T01:04:55Z"}
  ]};
  let source = "old";
  let uploads = 0;
  const reply = result => Response.json({success:true,result});
  async function request(url, {method,body}) {
    if (method === "PUT") {
      uploads++;
      assert.equal(url,"https://api.cloudflare.com/client/v4/accounts/example/workers/scripts/ai-reviewkit");
      assert.deepEqual(JSON.parse(body.get("metadata")), {main_module:"worker.js", ...settings});
      source = await body.get("worker.js").text();
      return reply({});
    }
    if (url.endsWith("/settings")) return reply(settings);
    if (url.endsWith("/deployments")) return reply({deployments:[{
      versions:[{version_id:"v"+uploads,percentage:100}]
    }]});
    const files = new FormData();
    files.append("worker.js",source);
    return new Response(files);
  }
  assert.match(await deploy("new",env,request),/verified v1/);
  assert.equal(source,"new");
  assert.match(await deploy("new",env,request),/Already deployed/);
  await assert.rejects(deploy("next",{...env,REVIEWKIT_D1_ID:"other"},request),/bindings/);
  await assert.rejects(deploy("next",{...env,BUDGET_RESET_UTC:"01T00:00:00Z"},request),/bindings/);
  assert.equal(uploads,1);
});

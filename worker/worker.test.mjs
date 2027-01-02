import { compact } from "./migrate.mjs";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { stripTypeScriptTypes } from "node:module";
import { Miniflare } from "miniflare";
import worker from "./worker.ts";

async function setup(t) {
  const contents = stripTypeScriptTypes(readFileSync("worker.ts", "utf8"));
  const config = {
    name: "infertrim-test",
    compatibilityDate: "2026-01-01",
    env: { DB: { type: "d1", id: "test" } },
    manifest: { mainModule: "worker.js", modules: { "worker.js": { type: "esm", contents } } }
  };
  const runtime = new Miniflare({ workers: [{ config }], cf: false, telemetry: { enabled: false } });
  t.after(() => runtime.dispose());
  const DB = await runtime.getD1Database("DB");
  const schema = readFileSync("schema.sql","utf8").replace(/^--.*$/gm,"")
    .split(/;(?=\s*(?:CREATE|INSERT|$))/).filter(x=>x.trim());
  await DB.batch(schema.map(x=>DB.prepare(x)));
  return {runtime, DB};
}

test("the shared budget rolls over at renewal, including across New Year", async t => {
  const {DB} = await setup(t);
  const token = randomBytes(32).toString("hex");
  const hash = s => createHash("sha256").update(s).digest("hex");
  await DB.prepare("INSERT INTO grants VALUES (?, 'sample')").bind(hash(token)).run();
  await DB.prepare("INSERT INTO budgets VALUES ('default',10000000000),('2026-12',100000000),('task',2000000000)").run();
  const env = {DB, BUDGET_RESET_UTC:"19T01:04:55Z"};
  const call = (path,body) => worker.fetch(new Request("https://local.test/projects/sample/"+path,{
    method:body?"POST":"GET", headers:{Authorization:"Bearer "+token}, body:JSON.stringify(body)}),env);
  const budget = async()=> (await call("budget")).json();
  const reserve = id=>call("reserve/"+id,{round:1,digest:hash(id),model:"terra",role:"code",
    version:0,bytes:1000,ceiling:100000000});
  t.mock.timers.enable({apis:["Date"],now:Date.parse("2026-12-26T00:00:00Z")});
  const dec = "a".repeat(16);
  assert.equal((await reserve(dec)).status,200);
  const before = await budget();
  assert.equal(before.period,"2026-12");
  assert.equal(before.next_reset_utc,"2027-01-19T01:04:55Z");
  assert.equal(before.available_usd,0.924272);
  t.mock.timers.setTime(Date.parse("2027-01-01T00:00:00Z"));
  await DB.prepare("UPDATE rounds SET created=datetime('now','-25 hours') WHERE review_id=?").bind(dec).run();
  assert.deepEqual(await budget(),{...before,recent_held_usd:0,unresolved_held_usd:0.075728,unresolved_count:1});
  t.mock.timers.setTime(Date.parse("2027-01-19T01:04:54.999Z"));
  assert.equal((await reserve("b".repeat(16))).status,200);
  assert.equal((await budget()).held_usd,0.151456);
  t.mock.timers.tick(1);
  const after = await budget();
  assert.equal(after.period,"2027-01");
  assert.equal(after.next_reset_utc,"2027-02-19T01:04:55Z");
  assert.equal(after.available_usd,100);
  assert.equal(after.unresolved_count,0);
  assert.equal(after.held_usd,0);
  assert.equal(after.task_limit_usd,20);
  assert.equal((await reserve("c".repeat(16))).status,200);
  assert.equal((await call("settle/"+dec,{round:1,digest:hash(dec),actual:2000000,
    result:{findings:[],verified:[]}})).status,200);
  assert.equal((await budget()).available_usd,99.924272);
  assert.deepEqual((await (await call("history")).json()).map(r=>r.period),["2027-01","2026-12","2026-12"]);
  env.BUDGET_RESET_UTC = "31T00:00:00Z";
  assert.equal((await reserve("d".repeat(16))).status,503);
  assert.equal((await call("budget")).status,503);
});

test("conditional bank reads follow all note changes and recheck both grants", async t => {
  const {runtime,DB}=await setup(t);
  const hash=s=>createHash("sha256").update(s).digest("hex");
  const token=randomBytes(32).toString("hex");
  const key=hash(token);
  const sql=(s,...args)=>DB.prepare(s).bind(...args).run();
  await sql("INSERT INTO grants VALUES (?, 'one')",key);
  await sql("INSERT INTO bank_readers VALUES (?)",key);
  const read=(tag="",suffix="?state=1")=>runtime.dispatchFetch("https://local.test/projects/one/bank"+suffix,
    {headers:{Authorization:"Bearer "+token,"If-None-Match":tag}});
  const initial=await read();
  assert.deepEqual(await initial.json(),[]);
  const empty=initial.headers.get("ETag");
  assert.ok(empty);
  const unchanged=await read(empty);
  assert.equal(unchanged.status,304);
  assert.equal(await unchanged.text(),"");
  assert.equal((await read(empty,"")).status,200);
  const note=text=>JSON.stringify({evidence:"Observed",lessons:[text],summary:"infertrim/verified/"+hash(text).slice(0,16)});
  const first=note("First"),second=note("Second"),edited=note("Edited");
  for (const body of [first,second])
    await sql("INSERT INTO review_notes(project,id,body) VALUES ('two',?,?)",hash(body).slice(0,16),body);
  const added=await read(empty);
  assert.deepEqual(await added.json(),[{text:"Second"},{text:"First"}]);
  await sql("UPDATE review_notes SET id=?,body=? WHERE body=?",hash(edited).slice(0,16),edited,first);
  const updated=await read(added.headers.get("ETag"));
  assert.deepEqual(await updated.json(),[{text:"Second"},{text:"Edited"}]);
  await sql("DELETE FROM review_notes WHERE body=?",edited);
  const deleted=await read(updated.headers.get("ETag"));
  assert.deepEqual(await deleted.json(),[{text:"Second"}]);
  const tag=deleted.headers.get("ETag");
  assert.equal((await read(tag)).status,304);
  await sql("DELETE FROM bank_readers");
  assert.equal((await read(tag)).status,403);
  await sql("INSERT INTO bank_readers VALUES (?)",key);
  await sql("DELETE FROM grants");
  assert.equal((await read(tag)).status,403);
});

test("workspace permission preserves separate histories and excludes named projects", async t => {
  const {runtime, DB} = await setup(t);
  const token = randomBytes(32).toString("hex");
  const hash = s => createHash("sha256").update(s).digest("hex");
  const call = (path, body) => runtime.dispatchFetch("https://local.test/projects/"+path,
    {method:body?"POST":"GET", headers:{Authorization:"Bearer "+token}, body:JSON.stringify(body)});
  const a="ws-"+hash("a").slice(0,24), b="ws-"+hash("b").slice(0,24);
  await DB.prepare("INSERT INTO budgets VALUES ('default',100000000)").run();
  assert.equal((await call(a+"/history")).status,403);
  await DB.prepare("INSERT INTO grants VALUES (?, 'ws-*')").bind(hash(token)).run();
  for (const name of ["one","ws-old","ws-"+"z".repeat(24)])
    assert.equal((await call(name+"/history")).status,403);
  assert.equal((await call(a+"/reserve/aaaaaaaaaaaaaaaa",{round:1,digest:hash("review"),model:"terra",
    role:"code",version:0,bytes:1000,ceiling:100000000})).status,200);
  assert.equal((await (await call(a+"/history")).json()).length,1);
  assert.deepEqual(await (await call(b+"/history")).json(),[]);
  await DB.prepare("DELETE FROM grants").run();
  assert.equal((await call(a+"/history")).status,403);
});

test("two devices share holds across projects and honor revocation", async t => {
  const {runtime, DB:db} = await setup(t);
  const [a,b] = [randomBytes(32).toString("hex"),randomBytes(32).toString("hex")];
  const hash = s => createHash("sha256").update(s).digest("hex");
  const sql = (s,...args) => db.prepare(s).bind(...args).run();
  await sql("INSERT INTO grants VALUES (?, 'one'), (?, 'one'), (?, 'two')",hash(a),hash(b),hash(b));
  const now = new Date();
  const month = now.toISOString().slice(0,7);
  const next = new Date(Date.UTC(now.getUTCFullYear(),now.getUTCMonth()+1,1)).toISOString().replace(".000","");
  const cap = 13000000;
  await sql("INSERT INTO budgets VALUES ('default',?)",cap);
  await sql("INSERT INTO budgets VALUES ('2000-01',?)",1);
  const x="a".repeat(16), y="b".repeat(16), z="c".repeat(16);
  const call = (key,path,data)=>runtime.dispatchFetch("https://local.test/projects/"+path,
      {method:data?"POST":"GET",headers:{Authorization:"Bearer "+key},body:data?JSON.stringify(data):undefined});
  const reserve = async (key,project,id,n=1,digest=hash(id+n)) =>
      (await call(key,project+"/reserve/"+id,{round:n,digest,model:"terra",role:"code",version:0,
        bytes:1000,ceiling:10000000})).status;
  const history = async (key,project)=>(await call(key,project+"/history")).json();
  assert.equal(await reserve(a,"two",z),403);
  assert.equal(await reserve(a,"one",x,2),409);
  assert.equal((await (await call(a,"one/budget")).json()).limit_usd,0.13);
  await sql("INSERT INTO budgets VALUES ('task',7572799)");
  assert.equal(await reserve(a,"one",x),409);
  assert.equal(await reserve(b,"two",z),409);
  await sql("UPDATE budgets SET cap=7572800 WHERE period='task'");
  const pair=await Promise.all([reserve(a,"one",x),reserve(b,"one",y)]);
  assert.deepEqual([...pair].sort(),[200,409]);
  const [winner,device]=pair[0]===200?[x,a]:[y,b];
  assert.equal(await reserve(b,"one",winner),409);
  assert.equal(await reserve(b,"two",z),409);
  assert.deepEqual(await history(a,"one"),await history(b,"one"));
  assert.equal((await history(b,"one"))[0].reserve,7572800);
  const budget=async()=> (await call(b,"two/budget")).json();
  const recent=await budget();
  assert.equal(recent.held_usd,0.075728);
  assert.equal(recent.recent_held_usd,0.075728);
  assert.equal(recent.unresolved_held_usd,0);
  assert.equal(recent.available_usd,0.054272);
  await sql("UPDATE rounds SET created=datetime('now','-25 hours') WHERE review_id=?",winner);
  assert.deepEqual(await budget(),{...recent,recent_held_usd:0,unresolved_held_usd:0.075728,unresolved_count:1});
  assert.equal(await reserve(b,"two",z),409);
  assert.deepEqual(await (await call(b,"one/report")).json(), [
    {role:"code",model:"terra",completed:0,verifications:0,incomplete:0,pending:1,spent_usd:0,held_usd:0.075728,
      findings:0,accepted:0,disputed:0,deferred:0,resolved:0,undecided:0}
  ]);
  assert.deepEqual(await (await call(b,"two/report")).json(), []);
  const finish={round:1,digest:hash(winner+1),actual:2000000,result:{findings:[],verified:[]}};
  const endpoint="one/settle/"+winner;
  assert.equal((await call(device,endpoint,{...finish,digest:hash("wrong")})).status,409);
  assert.equal((await call(device,endpoint,finish)).status,200);
  assert.equal((await call(device,endpoint,finish)).status,200);
  assert.equal((await call(device,endpoint,{...finish,actual:1})).status,409);
  assert.equal(await reserve(b,"one",winner,2),409);
  assert.deepEqual(await (await call(b,"two/budget")).json(),
    {period:month,next_reset_utc:next,limit_usd:0.13,task_limit_usd:0.075728,held_usd:0,spent_usd:0.02,available_usd:0.11,
     recent_held_usd:0,unresolved_held_usd:0,unresolved_count:0});
  await sql("UPDATE budgets SET cap=9572800 WHERE period='task'");
  assert.equal(await reserve(b,"one",winner,2),200);
  await sql("DELETE FROM budgets WHERE period='task'");
  await sql("UPDATE budgets SET cap=1000000000 WHERE period=?",month);
  await sql("DELETE FROM grants WHERE token_hash=?",hash(a));
  assert.equal((await call(a,"one/history")).status,403);
  assert.equal(await reserve(a,"one",z),403);
  assert.equal(await reserve(b,"two",z),200);
  assert.equal((await history(b,"two"))[0].id,z);
  await sql("INSERT INTO grants VALUES (?, 'one')",hash(a));
  const luna=await call(b,"two/reserve/"+ "d".repeat(16),{round:1,digest:hash("luna"),
    model:"luna",role:"code",version:0,bytes:1000,ceiling:9000000});
  assert.equal((await luna.json()).reserve,757280);
  const costPath="two/settle/"+"d".repeat(16);
  const partial={round:1,digest:hash("luna"),actual:250000,incomplete:true};
  assert.equal((await call(b,costPath,{...partial,actual:800000})).status,409);
  assert.equal((await call(b,costPath,{...partial,digest:hash("wrong")})).status,409);
  assert.equal((await call(b,costPath,partial)).status,200);
  assert.equal((await call(b,costPath,partial)).status,200);
  assert.equal((await call(b,costPath,{...partial,actual:1})).status,409);
  assert.equal((await call(b,costPath,{...finish,digest:partial.digest,actual:partial.actual})).status,409);
  const collection=JSON.parse(readFileSync("../examples/cases.json","utf8"));
  collection.cases=collection.cases.filter(c=>["confirmed","corrected"].includes(c.status));
  const raw=JSON.stringify(collection);
  const {digest,source,body}=await compact(raw,hash(raw),collection.cases);
  assert.equal(JSON.parse(body).cases[0].check,collection.cases[0].check);
  assert.equal("evidence" in JSON.parse(body).cases[0],false);
  await assert.rejects(compact(raw,hash("wrong"),collection.cases));
  collection.cases[0].evidence[0].text="altered";
  const damaged=JSON.stringify(collection);
  await assert.rejects(compact(damaged,hash(damaged),collection.cases));
  await sql("INSERT INTO lesson_sets VALUES ('one',?,?,?)",digest,source,body);
  const lessonPath="one/memory/"+digest;
  assert.equal((await call(a,lessonPath)).status,403);
  await sql("INSERT INTO memory_grants VALUES (?, 'one'), (?, 'one'), (?, 'two')",hash(a),hash(b),hash(b));
  assert.equal((await call(b,"two/memory/"+digest)).status,404);
  assert.equal((await call(b,lessonPath,collection)).status,405);
  assert.equal((await (await call(b,lessonPath)).json()).content,body);
  assert.equal((await (await call(b,"one/memory")).json())[0].digest,digest);
  assert.equal((await call(a,"one/bank")).status,403);
  await sql("INSERT INTO bank_readers VALUES (?), (?)",hash(a),hash(b));
  assert.equal((await call(a,"two/bank")).status,403);
  const url=await runtime.ready;
  url.hostname="127.0.0.1";
  const {stdout}=await promisify(execFile)("python",["-B","integration.py"],{
    env:{...process.env,TEST_ORIGIN:url.origin,TEST_A:a,TEST_B:b}});
  assert.match(stdout,/Shared workflow passed/);
  assert.match(stdout,/Verified D1 memory/);
  await sql("DELETE FROM bank_readers WHERE token_hash=?",hash(a));
  assert.equal((await call(a,"one/bank")).status,403);
  assert.equal((await call(a,"one/notes")).status,200);
  await sql("INSERT INTO bank_readers VALUES (?)",hash(a));
  const insert = (token,project,origin) => {
    const body={evidence:"Observed "+origin,lessons:["Compare the signed totals."],
      summary:"infertrim/verified/"+origin};
    return call(token,project+"/notes/"+hash(JSON.stringify(body)).slice(0,16),body);
  };
  const first=hash("first").slice(0,16),second=hash("second").slice(0,16);
  const race=await Promise.all([insert(a,"one",first),insert(b,"two",second)]);
  assert.deepEqual(race.map(r=>r.status),[200,200]);
  const results=await Promise.all(race.map(r=>r.json()));
  assert.equal(results.filter(r=>r.duplicate && r.confirmed).length,1);
  const [token,project,origin]=results[0].id?[a,"one",first]:[b,"two",second];
  assert.deepEqual(await (await insert(token,project,origin)).json(),results.find(r=>r.id));
  assert.ok((await (await insert(a,"one",z)).json()).duplicate);
  const bank=await (await call(a,"one/bank")).json();
  assert.equal(bank.filter(r=>r.text==="Compare the signed totals.").length,1);
  const text="Verify rounding before export.",legacy=hash("old-note").slice(0,16);
  const old={domain:"finance",evidence:"Compared export",lessons:[text],summary:"infertrim/verified/"+legacy};
  const id=hash(JSON.stringify(old)).slice(0,16);
  assert.equal((await call(a,"one/notes/"+id,old)).status,400);
  await sql("INSERT INTO review_notes(project,id,body) VALUES (?,?,?)","one",id,JSON.stringify(old));
  const matches=async()=> (await (await call(b,"two/bank")).json()).filter(r=>r.text===text);
  assert.deepEqual(await matches(),[{text}]);
  const retire={evidence:old.evidence,lessons:[text],summary:"infertrim/retired/"+legacy};
  const key=hash(JSON.stringify(retire)).slice(0,16);
  assert.equal((await call(a,"one/notes/"+key,retire)).status,200);
  assert.deepEqual(await matches(),[]);
  console.log(stdout);
});

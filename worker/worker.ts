type Env = { DB: D1Database; ARCHIVE?: R2Bucket };
type Input = Record<string, unknown>;

function object(v: unknown): v is Input {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
function amount(v: unknown): v is number {
  return typeof v === "number" && Number.isSafeInteger(v) && v >= 0;
}
function invalid(status = 400) {
  return new Response(null, {status});
}
function reply(body: unknown) {
  return Response.json(body, {headers: {"Cache-Control": "no-store"}});
}

// One statement serializes competing reservations. An interrupted run holds its full amount.
const claim = `
INSERT INTO rounds(project,review_id,round,role,model,digest,ceiling,reserve,period,owner)
SELECT ?1,?2,?3,?4,?5,?6,?7,?8,?9,?10
WHERE EXISTS (SELECT 1 FROM grants WHERE project=?1 AND token_hash=?10)
AND ?8 <= (SELECT cap FROM budgets WHERE period=?9)
  - (SELECT COALESCE(SUM(COALESCE(actual,reserve)),0) FROM rounds WHERE period=?9)
AND NOT EXISTS (SELECT 1 FROM rounds WHERE project=?1 AND digest=?6 AND actual IS NULL)
AND ((?3=1 AND ?8<=?7) OR (?3=2 AND EXISTS (
  SELECT 1 FROM rounds WHERE project=?1 AND review_id=?2 AND round=1
  AND model=?5 AND role=?4 AND ceiling=?7 AND actual+?8<=ceiling
  AND json_array_length(decisions)=?11 AND outcome IS NOT NULL)))
ON CONFLICT DO NOTHING`;

function outcome(value: unknown) {
  if (!object(value) || !Array.isArray(value.findings) || !Array.isArray(value.verified)
      || !value.verified.every(n => amount(n) && n > 0)) return null;
  const findings = [];
  for (const f of value.findings) {
    if (!object(f)) return null;
    const {severity, source, quote, issue, impact, correction} = f;
    if (![severity,source,quote,issue,impact,correction].every(x => typeof x === "string")) return null;
    findings.push({severity,source,quote,issue,impact,correction});
  }
  return JSON.stringify({findings,verified:value.verified});
}

async function sha256(bytes: Uint8Array<ArrayBuffer>) {
  const hash = await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,"0")).join("");
}

async function readBody(request: Request, limit: number) {
  if (!request.body) return invalid();
  let size=0;
  const bounded=request.body.pipeThrough(new TransformStream<Uint8Array,Uint8Array>({
    transform(chunk, controller) {
      size+=chunk.byteLength;
      if (size>limit) controller.error(new Error("Oversized request"));
      else controller.enqueue(chunk);
    }
  }));
  const bytes=await new Response(bounded).arrayBuffer().catch(()=>null);
  if (size>limit) return invalid(413);
  if (!bytes) return invalid();
  return new Uint8Array(bytes);
}

async function caseIndex(pack: unknown) {
  if (!object(pack) || Object.keys(pack).length!==2 || pack.version!==1 ||
      !Array.isArray(pack.cases) || !pack.cases.length || pack.cases.length>100) return null;
  const ids=new Set<string>();
  const index=[];
  const fields="id title category component revision correction finding check expected status".split(" ");
  for (const row of pack.cases) {
    if (!object(row) || Object.keys(row).length!==fields.length+1 ||
        fields.some(k=>typeof row[k]!=="string" || !row[k].trim())) return null;
    const {id,title,category,component,status,evidence}=row;
    if (typeof id!=="string" || !/^[a-z0-9][a-z0-9-]{0,79}$/.test(id) || ids.has(id) ||
        !["confirmed","corrected","rejected","unresolved","superseded"].includes(String(status)) ||
        !Array.isArray(evidence) || !evidence.length) return null;
    ids.add(id);
    const labels=new Set<string>();
    for (const entry of evidence) {
      if (!object(entry) || Object.keys(entry).length!==3 ||
          typeof entry.label!=="string" || !entry.label.trim() || labels.has(entry.label) ||
          typeof entry.text!=="string" || !entry.text.trim() ||
          await sha256(new TextEncoder().encode(entry.text))!==entry.sha256) return null;
      labels.add(entry.label);
    }
    index.push({id,title,category,component,status});
  }
  const text=JSON.stringify(index);
  return new TextEncoder().encode(text).length<=65536 ? text : null;
}

async function archive(request: Request, {DB,ARCHIVE}: Env, project: string, key: string, pin?: string) {
  if (!ARCHIVE) return invalid(503);
  if (!await DB.prepare("SELECT 1 FROM memory_grants WHERE project=? AND token_hash=?")
      .bind(project,key).first()) return invalid(403);
  if (!pin && request.method==="GET") {
    const before=new URL(request.url).searchParams.get("before");
    const list=await DB.prepare(`SELECT rowid AS cursor,digest,bytes,cases_json,created FROM collections
      WHERE project=? AND rowid<? ORDER BY rowid DESC LIMIT 20`)
      .bind(project,Number(before ?? Number.MAX_SAFE_INTEGER)).all<{cases_json:string}>();
    return reply(list.results.map(({cases_json,...row})=>({...row,cases:JSON.parse(cases_json)})));
  }
  if (!pin) return invalid();
  const name="projects/"+project+"/memory/"+pin+".json";
  const exists=await DB.prepare("SELECT 1 FROM collections WHERE project=? AND digest=?")
      .bind(project,pin).first();
  if (request.method==="GET") {
    if (!exists) return invalid(404);
    const saved=await ARCHIVE.get(name);
    if (!saved) return invalid(503);
    const bytes=new Uint8Array(await saved.arrayBuffer());
    if (await sha256(bytes)!==pin) return invalid(503);
    return reply({content:new TextDecoder().decode(bytes)});
  }
  if (request.method!=="POST") return invalid(405);
  const bytes=await readBody(request,8388608);
  if (bytes instanceof Response) return bytes;
  if (await sha256(bytes)!==pin) return invalid();
  const text=new TextDecoder().decode(bytes);
  let pack: unknown;
  try { pack=JSON.parse(text); } catch { return invalid(); }
  if (JSON.stringify(pack)!==text) return invalid();
  const index=await caseIndex(pack);
  if (!index) return invalid();
  const prior=await ARCHIVE.get(name);
  if (prior) {
    if (await sha256(new Uint8Array(await prior.arrayBuffer()))!==pin) return invalid(503);
  } else {
    await ARCHIVE.put(name,bytes,{sha256:pin});
    const saved=await ARCHIVE.get(name);
    if (!saved || await sha256(new Uint8Array(await saved.arrayBuffer()))!==pin) return invalid(503);
  }
  await DB.prepare(`INSERT INTO collections(project,digest,bytes,cases_json) VALUES(?,?,?,?)
    ON CONFLICT(project,digest) DO NOTHING`).bind(project,pin,bytes.length,index).run();
  return reply({sha256:pin,bytes:bytes.length});
}

export default {
  async fetch(request, env) {
    const {DB}=env;
    const token = request.headers.get("Authorization")?.match(/^Bearer ([A-Za-z0-9_-]{32,128})$/)?.[1];
    if (!token) return invalid(401);
    const key=await sha256(new TextEncoder().encode(token));
    const url = new URL(request.url);
    const path = url.pathname;
    const [,project,action,id] =
      /^\/projects\/([a-z0-9-]{1,64})\/(history|report|show|reserve|reserve-output|settle|respond|budget|memory|notes)(?:\/([a-f0-9]{16}|[a-f0-9]{64}))?$/.exec(path) ?? [];
    if (!project) return invalid(404);
    if (!await DB.prepare("SELECT 1 FROM grants WHERE project=? AND token_hash=?").bind(project,key).first())
      return invalid(403);
    if (action==="memory") {
      if (id && id.length!==64) return invalid(404);
      return archive(request,env,project,key,id);
    }
    if (id && id.length!==16) return invalid(404);
    const period = new Date().toISOString().slice(0,7);
    if (request.method === "GET" && action === "budget" && !id) {
      const amounts = await DB.prepare(`
        SELECT COALESCE((SELECT cap FROM budgets WHERE period=?1),
                        (SELECT cap FROM budgets WHERE period='default'),0) AS cap,
          COALESCE(SUM(actual),0) AS spent,
          COALESCE(SUM(CASE WHEN actual IS NULL THEN reserve ELSE 0 END),0) AS held
        FROM rounds WHERE period=?1`).bind(period).first<{cap:number;spent:number;held:number}>();
      if (!amounts) return invalid(503);
      const {cap,spent,held}=amounts;
      return reply({period,limit_usd:cap/1e8,spent_usd:spent/1e8,held_usd:held/1e8,
        available_usd:Math.max(0,cap-spent-held)/1e8});
    }
    if (request.method === "GET" && action === "report" && !id) {
      const rows = await DB.prepare(`
        WITH totals AS (
          SELECT role, model, COUNT(outcome) FILTER (WHERE round=1) completed,
            COUNT(outcome) FILTER (WHERE round=2) verifications,
            SUM(actual IS NOT NULL AND outcome IS NULL) incomplete, SUM(actual IS NULL) pending,
            TOTAL(actual)/1e8 spent_usd, TOTAL(reserve) FILTER (WHERE actual IS NULL)/1e8 held_usd
          FROM rounds WHERE project=?1 GROUP BY role, model
        ), findings AS (
          SELECT r.role, r.model, CASE
            WHEN f.key+1 IN (SELECT value FROM json_each(v.outcome,'$.verified')) THEN 'resolved'
            ELSE COALESCE((SELECT json_extract(d.value,'$.status') FROM json_each(r.decisions) d
              WHERE json_extract(d.value,'$.finding')=f.key+1 ORDER BY d.key DESC LIMIT 1),'undecided')
            END status
          FROM rounds r JOIN json_each(r.outcome,'$.findings') f
          LEFT JOIN rounds v ON v.project=r.project AND v.review_id=r.review_id AND v.round=2
          WHERE r.project=?1 AND r.round=1
        )
        SELECT t.*, COUNT(status) findings,
          COUNT(*) FILTER (WHERE status='accepted') accepted,
          COUNT(*) FILTER (WHERE status='disputed') disputed,
          COUNT(*) FILTER (WHERE status='deferred') deferred,
          COUNT(*) FILTER (WHERE status='resolved') resolved,
          COUNT(*) FILTER (WHERE status='undecided') undecided
        FROM totals t LEFT JOIN findings USING(role,model)
        GROUP BY t.role,t.model ORDER BY t.role,t.model`).bind(project).all();
      return reply(rows.results);
    }
    if (request.method === "GET" && action === "history" && !id) {
      const rows = await DB.prepare(`
        SELECT rowid AS cursor,review_id AS id, round, role, model, created, reserve, period, actual
        FROM rounds WHERE project=? AND rowid < ? ORDER BY rowid DESC LIMIT 100`)
        .bind(project,Number(url.searchParams.get("before") ?? Number.MAX_SAFE_INTEGER)).all();
      return reply(rows.results);
    }
    if (action === "notes" && request.method === "GET") {
      const before = Number(url.searchParams.get("before") ?? Number.MAX_SAFE_INTEGER);
      if (!amount(before)) return invalid();
      const rows = await DB.prepare(`SELECT rowid AS cursor,id,created,body FROM review_notes
        WHERE project=? AND rowid < ? ORDER BY rowid DESC LIMIT 25`)
        .bind(project,before).all<{cursor:number;id:string;created:string;body:string}>();
      return reply(rows.results.map(({body,...meta}) => ({...meta,note:JSON.parse(body)})));
    }
    if (!id) return invalid(404);
    if (request.method === "GET" && action === "show") {
      const rows = await DB.prepare(`
        SELECT round,role,model,created,reserve,period,actual,decisions,outcome,settled
        FROM rounds WHERE project=? AND review_id=? ORDER BY round`).bind(project,id)
        .all<{decisions:string; outcome:string|null}>();
      if (!rows.results.length) return invalid(404);
      return reply(rows.results.map(({outcome,decisions,...meta}) => ({
        ...meta, result:outcome ? JSON.parse(outcome) : null, decision_history:JSON.parse(decisions)
      })));
    }
    if (request.method !== "POST") return invalid(405);
    const bytes=await readBody(request,128000);
    if (bytes instanceof Response) return bytes;
    const body: unknown = await new Response(bytes).json().catch(()=>null);
    if (!object(body)) return invalid();
    if (action === "notes") {
      const {domain,summary,evidence,lessons} = body;
      const valid = (x: unknown) => typeof x === "string" && x.trim() && x.length <= 1200;
      if ((domain !== "finance" && domain !== "engineering") || !valid(summary) || !valid(evidence)
          || !Array.isArray(lessons) || lessons.length > 10 || !lessons.every(valid)
          || Object.keys(body).length !== 4) return invalid();
      const note = JSON.stringify({domain,summary,evidence,lessons});
      const saved = await DB.prepare(`INSERT INTO review_notes(project,id,body) VALUES (?,?,?)
        ON CONFLICT(project,id) DO NOTHING`).bind(project,id,note).run();
      if (!saved.meta.changes && !await DB.prepare(
          "SELECT 1 FROM review_notes WHERE project=? AND id=? AND body=?").bind(project,id,note).first())
        return invalid(409);
      return reply({id});
    }
    const {round,digest,version} = body;
    if (action === "respond") {
      const {finding,status,reason}=body;
      if (!amount(version) || !amount(finding) || finding<1 || typeof reason!=="string"
          || !reason.trim() || reason.length>4096 || typeof status!=="string"
          || !["accepted","deferred","disputed"].includes(status)) return invalid();
      const event=JSON.stringify({finding,status,reason,at:new Date().toISOString()});
      const update=await DB.prepare(`UPDATE rounds SET decisions=json_insert(decisions,'$[#]',json(?1))
        WHERE project=?2 AND review_id=?3 AND round=1 AND json_array_length(decisions)=?4
        AND length(decisions)<200000 AND json_array_length(outcome,'$.findings')>=?5
        AND EXISTS (SELECT 1 FROM grants WHERE project=?2 AND token_hash=?6)
        AND NOT EXISTS (SELECT 1 FROM rounds WHERE project=?2 AND review_id=?3 AND round=2)`)
        .bind(event,project,id,version,finding,key).run();
      return update.meta.changes===1 ? reply(JSON.parse(event)) : invalid(409);
    }
    if ((round!==1 && round!==2) || typeof digest!=="string" || !/^[a-f0-9]{64}$/.test(digest))
      return invalid();
    if (action === "reserve" || action === "reserve-output") {
      const output=action==="reserve" ? 4096 : body.max_output_tokens;
      if (!amount(output) || !output || output>128000) return invalid();
      const {model,role,ceiling,bytes}=body;
      const rate=model==="luna"?10:model==="terra"?100:model==="sol"?200:model==="astra"?800:0;
      if (!rate || !amount(version) || !amount(bytes) || !bytes || bytes+16384>260000
          || !amount(ceiling) || !ceiling || typeof role!=="string" || !["code","finance","project","develop"].includes(role)
          || (role==="develop" && round!==1))
        return invalid();
      const reserve=rate*((bytes+16384)*2+10*output);
      const [,result]=await DB.batch([
        DB.prepare("INSERT OR IGNORE INTO budgets(period,cap) SELECT ?,cap FROM budgets WHERE period='default'")
          .bind(period),
        DB.prepare(claim).bind(project,id,round,role,model,digest,ceiling,reserve,period,key,version)
      ]);
      return result?.meta.changes===1 ? reply({reserve}) : invalid(409);
    }
    if (action === "settle") {
      const incomplete=body.incomplete===true && !("result" in body);
      const proposal=object(body.result) && typeof body.result.action==="string"
        && ["investigate","design","implement"].includes(body.result.action)
        ? JSON.stringify({action:body.result.action}) : null;
      const clean=incomplete ? null : proposal ?? outcome(body.result);
      if (!amount(body.actual) || !body.actual || (!clean && !incomplete)) return invalid();
      const updated=await DB.prepare(`UPDATE rounds SET actual=?1,outcome=?2,settled=COALESCE(settled,CURRENT_TIMESTAMP)
        WHERE project=?3 AND review_id=?4 AND round=?5 AND digest=?6 AND owner=?7
        AND EXISTS (SELECT 1 FROM grants WHERE project=?3 AND token_hash=?7)
        AND (?2 IS NULL OR (role='develop')=(json_type(?2,'$.action') IS NOT NULL))
        AND ?1<=reserve AND (actual IS NULL OR (actual=?1 AND outcome IS ?2))`)
        .bind(body.actual,clean,project,id,round,digest,key).run();
      return updated.meta.changes===1 ? reply({settled:true}) : invalid(409);
    }
    return invalid(404);
  }
} satisfies ExportedHandler<Env>;

type Env = { DB: D1Database; BUDGET_RESET_UTC?: string };
type Input = Record<string, unknown>;

function budgetCycle(reset = "01T00:00:00Z") {
  if (!/^(0[1-9]|1\d|2[0-8])T([01]\d|2[0-3]):[0-5]\d:[0-5]\dZ$/.test(reset)) return null;
  const now = new Date();
  const month = (index:number) => new Date(Date.UTC(now.getUTCFullYear(),index,1)).toISOString().slice(0,7);
  const current = now.getUTCMonth();
  const start = now.getTime() < Date.parse(month(current)+"-"+reset) ? current-1 : current;
  return {period:month(start), next_reset_utc:month(start+1)+"-"+reset};
}

function object(v: unknown): v is Input {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
function amount(v: unknown): v is number {
  return typeof v === "number" && Number.isSafeInteger(v) && v >= 0;
}
function noteDigest(note:Input) {
  return sha256(new TextEncoder().encode(JSON.stringify(note,Object.keys(note).sort())));
}
function invalid(status = 400) {
  return new Response(null, {status});
}
function reply(body: unknown) {
  return Response.json(body, {headers: {"Cache-Control": "no-store"}});
}

function authorized(project:string, token:string) {
  return `SELECT 1 FROM grants WHERE token_hash=${token} AND
    (project=${project} OR (project='ws-*' AND length(${project})=27
      AND ${project} GLOB 'ws-*' AND substr(${project},4) NOT GLOB '*[^0-9a-f]*'))`;
}

const claim = `
INSERT INTO rounds(project,review_id,round,role,model,digest,ceiling,reserve,period,owner)
SELECT ?1,?2,?3,?4,?5,?6,?7,?8,?9,?10
WHERE EXISTS (${authorized("?1","?10")})
AND ?8 <= (SELECT cap FROM budgets WHERE period=?9)
  - (SELECT COALESCE(SUM(COALESCE(actual,reserve)),0) FROM rounds WHERE period=?9)
AND NOT EXISTS (SELECT 1 FROM rounds WHERE project=?1 AND digest=?6 AND actual IS NULL)
AND ?8 + CASE WHEN ?3=2 THEN (
  SELECT actual FROM rounds WHERE project=?1 AND review_id=?2 AND round=1
) ELSE 0 END <= min(?7,coalesce((SELECT cap FROM budgets WHERE period='task'),?7))
AND (?3=1 OR (?3=2 AND EXISTS (
  SELECT 1 FROM rounds WHERE project=?1 AND review_id=?2 AND round=1
  AND model=?5 AND role=?4 AND ceiling=?7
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

async function lessons(db: D1Database, project: string, key: string, pin?: string) {
  if (!await db.prepare("SELECT 1 FROM memory_grants WHERE project=? AND token_hash=?")
      .bind(project,key).first()) return invalid(403);
  if (!pin) {
    const rows = await db.prepare(`SELECT digest,source,json_array_length(body,'$.cases') AS cases
      FROM lesson_sets WHERE project=? ORDER BY digest`).bind(project).all();
    return reply(rows.results);
  }
  const row = await db.prepare("SELECT body FROM lesson_sets WHERE project=? AND digest=?")
    .bind(project,pin).first<{body:string}>();
  if (!row) return invalid(404);
  if (await sha256(new TextEncoder().encode(row.body)) !== pin) return invalid(503);
  return reply({content:row.body});
}

async function bank(db: D1Database, key: string, lifecycle: boolean, seen: string | null) {
  const access=await db.prepare("SELECT version FROM bank_readers CROSS JOIN bank_version WHERE token_hash=?")
    .bind(key).first<{version:string}>();
  if (!access) return invalid(403);
  const headers=(version:string)=>({"Cache-Control":"private, no-cache","Vary":"Authorization",
    ETag:`"bank-v1-${Number(lifecycle)}-${version}"`});
  const current=headers(access.version);
  if (seen===current.ETag) return new Response(null,{status:304,headers:current});
  const {results}=await db.prepare(`SELECT v.version,n.rowid AS seq,n.project,n.id,n.body
    FROM bank_version v LEFT JOIN review_notes n ON true ORDER BY n.rowid DESC`)
    .all<{version:string;seq:number;project:string;id:string;body:string|null}>();
  if (!results[0]) return invalid(503);
  const states=new Map<string,{value:string;seq:number}>();
  const feedback=new Map<string,{revision:number;text:string;seq:number}>();
  const curated=[];
  const digest=(value:unknown)=>sha256(new TextEncoder().encode(JSON.stringify(value)));
  for (const {seq,project,id,body} of results) {
    if (body===null) continue;
    const note=JSON.parse(body);
    const {evidence,lessons,summary}: {
      evidence:string;lessons:string[];summary:string
    }=note;
    const prefix=project+"/";
    if (!lessons.length) {
      const state=/^infertrim\/state\/([a-z0-9-]+)\/\d+$/.exec(summary);
      if (state && !states.has(prefix+state[1])) states.set(prefix+state[1],{value:evidence,seq});
      continue;
    }
    const confirm=await noteDigest(note);
    if (confirm.slice(0,16)!==id) return invalid(503);
    const tag=/^infertrim\/(verified|retired)\/([a-f0-9]{16})(?:\/(\d{1,12}))?$/.exec(summary);
    if (tag && lessons.length===1 && lessons[0]) {
      const revision=Number(tag[3] ?? Number(tag[1]==="retired"));
      const origin=prefix+tag[2];
      if (revision%2!==Number(tag[1]==="retired")) return invalid(503);
      if ((feedback.get(origin)?.revision ?? -1)<revision)
        feedback.set(origin,{revision,text:lessons[0],seq});
    } else curated.push({prefix,id,lessons,confirm});
  }
  const rules=new Map<string,{text:string;seq:number;retired:boolean}>();
  function include(text:string,seq:number,retired:boolean) {
    if ((rules.get(text)?.seq ?? -1)<seq) rules.set(text,{text,seq,retired});
  }
  for (const {revision,text,seq} of feedback.values())
    include(text,revision ? seq : 0,revision%2===1);
  for (const {prefix,id,lessons,confirm} of curated) {
    if (states.get(prefix+"note-"+id)?.value!==JSON.stringify(confirm)) continue;
    for (const text of lessons) {
      const state=states.get(prefix+"lesson-"+await digest(["note:"+id,text]));
      include(text,state?.seq ?? 0,!!state && state.value!=="false");
    }
  }
  return Response.json([...rules.values()].filter(r=>!r.retired).map(({text,seq})=>
    lifecycle && seq ? {text,restored:true} : {text}),{headers:headers(results[0].version)});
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
      /^\/projects\/([a-z0-9-]{1,64})\/(history|report|show|reserve|reserve-output|settle|respond|budget|memory|notes|bank)(?:\/([a-f0-9]{16}|[a-f0-9]{64}))?$/.exec(path) ?? [];
    if (!project) return invalid(404);
    if (!await DB.prepare(authorized("?1","?2")).bind(project,key).first())
      return invalid(403);
    if (action==="bank" && request.method==="GET" && !id)
      return bank(DB,key,url.searchParams.get("state")==="1",request.headers.get("If-None-Match"));
    if (action==="memory") {
      if (id && id.length!==64) return invalid(404);
      if (request.method !== "GET") return invalid(405);
      return lessons(DB,project,key,id);
    }
    if (id && id.length!==16) return invalid(404);
    if (request.method === "GET" && action === "budget" && !id) {
      const cycle = budgetCycle(env.BUDGET_RESET_UTC);
      if (!cycle) return invalid(503);
      const amounts = await DB.prepare(`
        SELECT COALESCE((SELECT cap FROM budgets WHERE period=?1),
                        (SELECT cap FROM budgets WHERE period='default'),0) AS cap,
          (SELECT cap FROM budgets WHERE period='task') AS task,
          COALESCE(SUM(actual),0) AS spent,
          COALESCE(SUM(reserve) FILTER (WHERE actual IS NULL),0) AS held,
          COALESCE(SUM(reserve) FILTER (WHERE actual IS NULL AND created<=datetime('now','-24 hours')),0) AS unresolved,
          COUNT(*) FILTER (WHERE actual IS NULL AND created<=datetime('now','-24 hours')) AS unresolved_count
        FROM rounds WHERE period=?1`).bind(cycle.period).first<{
          cap:number;task:number|null;spent:number;held:number;unresolved:number;unresolved_count:number
        }>();
      if (!amounts) return invalid(503);
      const {cap,task,spent,held,unresolved,unresolved_count}=amounts;
      return reply({...cycle,limit_usd:cap/1e8,task_limit_usd:task===null?undefined:task/1e8,spent_usd:spent/1e8,held_usd:held/1e8,
        recent_held_usd:(held-unresolved)/1e8,unresolved_held_usd:unresolved/1e8,unresolved_count,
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
      const {summary,evidence,lessons} = body;
      const valid = (x: unknown) => typeof x === "string" && x.trim() && x.length <= 1200;
      if (!valid(summary) || !valid(evidence)
          || !Array.isArray(lessons) || lessons.length > 10 || !lessons.every(valid)
          || Object.keys(body).length !== 3) return invalid();
      const note = JSON.stringify({summary,evidence,lessons});
      const fingerprint=await noteDigest(body);
      if (fingerprint.slice(0,16)!==id) return invalid();
      const initial = lessons.length === 1 && typeof summary === "string"
        && /^infertrim\/verified\/[a-f0-9]{16}$/.test(summary);
      const saved = await DB.prepare(`INSERT INTO review_notes(project,id,body)
        SELECT ?1,?2,?3 WHERE ?4=0 OR NOT EXISTS (
          SELECT 1 FROM review_notes WHERE
          (project=?1 OR EXISTS (SELECT 1 FROM bank_readers WHERE token_hash=?5))
          AND json_extract(body,'$.summary') GLOB 'infertrim/verified/????????????????'
          AND substr(json_extract(body,'$.summary'),20) NOT GLOB '*[^0-9a-f]*'
          AND json_array_length(body,'$.lessons')=1
          AND ((project=?1 AND json_extract(body,'$.summary')=json_extract(?3,'$.summary')) OR
              json_extract(body,'$.lessons[0]')=json_extract(?3,'$.lessons[0]')))
        ON CONFLICT(project,id) DO NOTHING`).bind(project,id,note,Number(initial),key).run();
      if (!saved.meta.changes) {
        const existing = await DB.prepare("SELECT body FROM review_notes WHERE project=? AND id=?")
          .bind(project,id).first<{body:string}>();
        if (!existing && initial) {
          const same=await DB.prepare(`SELECT 1 FROM review_notes WHERE project=?1
            AND json_extract(body,'$.summary')=?2`).bind(project,summary).first();
          if (same) return invalid(409);
          return reply({duplicate:true,confirmed:id});
        }
        if (existing?.body !== note) return invalid(409);
      }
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
        AND EXISTS (${authorized("?2","?6")})
        AND NOT EXISTS (SELECT 1 FROM rounds WHERE project=?2 AND review_id=?3 AND round=2)`)
        .bind(event,project,id,version,finding,key).run();
      return update.meta.changes===1 ? reply(JSON.parse(event)) : invalid(409);
    }
    if ((round!==1 && round!==2) || typeof digest!=="string" || !/^[a-f0-9]{64}$/.test(digest))
      return invalid();
    if (action === "reserve" || action === "reserve-output") {
      const cycle = budgetCycle(env.BUDGET_RESET_UTC);
      if (!cycle) return invalid(503);
      const {period} = cycle;
      const output=action==="reserve" ? 4096 : body.max_output_tokens;
      if (!amount(output) || !output || output>128000) return invalid();
      const {model,role,ceiling,bytes}=body;
      const rate=model==="luna"?10:model==="terra"?100:model==="sol"?200:model==="astra"?800:0;
      if (!rate || !amount(version) || !amount(bytes) || !bytes || bytes+16384>260000
          || !amount(ceiling) || !ceiling || typeof role!=="string" || !["code","finance","project","develop"].includes(role)
          || (role==="develop" && round!==1))
        return invalid();
      const reserve=rate*((bytes+16384)*2+10*output);
      if ("expected_reserve" in body && body.expected_reserve!==reserve) return invalid(412);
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
        AND EXISTS (${authorized("?3","?7")})
        AND (?2 IS NULL OR (role='develop')=(json_type(?2,'$.action') IS NOT NULL))
        AND ?1<=reserve AND (actual IS NULL OR (actual=?1 AND outcome IS ?2))`)
        .bind(body.actual,clean,project,id,round,digest,key).run();
      return updated.meta.changes===1 ? reply({settled:true}) : invalid(409);
    }
    return invalid(404);
  }
} satisfies ExportedHandler<Env>;

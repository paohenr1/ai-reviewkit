// Convert one pinned v1 archive in memory. Never persist evidence or credentials.
export async function compact(raw, pin, index) {
  const digest = async text => Array.from(new Uint8Array(
    await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text))),
    b => b.toString(16).padStart(2,"0")).join("");
  if (await digest(raw)!==pin) throw Error("Source digest mismatch");
  const pack=JSON.parse(raw);
  if (pack.version!==1 || !pack.cases.length || pack.cases.length!==index.length)
    throw Error("Inventory mismatch");
  const seen=new Set();
  const cases=[];
  for (const [i,c] of pack.cases.entries()) {
    if (!["confirmed","corrected"].includes(c.status) || seen.has(c.id)
        || !["id","title","component","category","status"].every(k=>index[i][k]===c[k]))
      throw Error("Unverified or conflicting source");
    seen.add(c.id);
    if (!c.evidence.length) throw Error("Missing source evidence");
    for (const e of c.evidence)
      if (await digest(e.text)!==e.sha256) throw Error("Invalid evidence");
    const lesson={};
    for (const k of "id title category component revision correction finding check expected status".split(" ")) {
      if (typeof c[k]!=="string" || !c[k].trim() || c[k].length>1200) throw Error("Invalid summary");
      lesson[k]=c[k];
    }
    cases.push(lesson);
  }
  const body=JSON.stringify({version:2,source:pin,cases});
  return {digest:await digest(body),source:pin,body};
}

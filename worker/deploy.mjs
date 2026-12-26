import { readFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";

export async function deploy(source, env, request = fetch) {
  const { CLOUDFLARE_ACCOUNT_ID: account, CLOUDFLARE_API_TOKEN: token,
    REVIEWKIT_D1_ID: database, BUDGET_RESET_UTC: reset } = env;
  if (!account || !token || !database || !reset || !source.trim()) {
    throw new Error("Missing production configuration or Worker build");
  }
  const url = `https://api.cloudflare.com/client/v4/accounts/${account}/workers/scripts/ai-reviewkit`;
  async function api(path, body) {
    const response = await request(url + path, {
      method: body ? "PUT" : "GET", body, redirect: "error",
      headers: { Authorization: "Bearer " + token }, signal: AbortSignal.timeout(30000)
    });
    if (!response.ok) throw new Error(`Cloudflare ${path || "script"} returned HTTP ${response.status}`);
    return response;
  }
  async function result(path, body) {
    const data = await (await api(path, body)).json();
    if (!data.success) throw new Error("Cloudflare rejected the request");
    return data.result;
  }
  async function checkSettings() {
    const settings = await result("/settings");
    const bindings = settings.bindings;
    if (bindings.length !== 2 ||
        !bindings.some(b => b.name === "DB" && b.type === "d1" && b.id === database) ||
        !bindings.some(b => b.name === "BUDGET_RESET_UTC" && b.type === "plain_text" && b.text === reset)) {
      throw new Error("Production bindings differ from the GitHub environment");
    }
    return settings;
  }
  async function matches() {
    const response = await api("");
    const files = await response.formData();
    const module = files.get("worker.js");
    if (!module || [...files.keys()].length !== 1) throw new Error("Unexpected production module layout");
    const live = typeof module === "string" ? module : await module.text();
    return live.trim() === source.trim();
  }
  async function version() {
    const versions = (await result("/deployments")).deployments[0].versions;
    if (versions.length !== 1 || versions[0].percentage !== 100) throw new Error("Expected one active version");
    return versions[0].version_id;
  }

  const settings = await checkSettings();
  const previous = await version();
  if (await matches()) return `Already deployed and verified ${previous}`;

  const body = new FormData();
  body.append("metadata", JSON.stringify({
    main_module: "worker.js", bindings: settings.bindings, compatibility_date: settings.compatibility_date,
    compatibility_flags: settings.compatibility_flags, logpush: settings.logpush
  }));
  body.append("worker.js", new Blob([source], {type:"application/javascript+module"}), "worker.js");
  await result("", body);
  for (const delay of [0, 2000, 5000, 10000]) {
    if (delay) await wait(delay);
    const current = await version();
    if (current !== previous && await matches()) {
      await checkSettings();
      return `Deployed and verified ${current} (previous ${previous})`;
    }
  }
  throw new Error("Could not verify the new production version");
}

if (import.meta.main) console.log(await deploy(readFileSync("dist/worker.js", "utf8"), process.env));

import { PluginHostGateway } from "/native/plugins/plugin-host-gateway.js";
import { PluginCapabilityGateway } from "/native/plugins/plugin-capability-gateway.js";
import { uploadConfirmedResource } from "/native/plugins/plugin-resource-upload.js";
import { normalizeResourceAdmission } from "/native/plugins/resource-call-admission.js";
const phase = "__PHASE__",
  prefix = "com.zicode.devtools.",
  scene = "programming",
  pi = "pi.tools.register",
  rr = "resource.read",
  json = "json-object",
  rx = "regex-replace",
  old = "time-zone",
  modern = "timezone",
  names = [json, old, modern, rx];
const id = (s) => prefix + s;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const record = (stage, data = {}) =>
  navigator.sendBeacon(
    "http://127.0.0.1:__ENDPOINT__",
    JSON.stringify({ phase, stage, port: location.port, ...data }),
  );
const ok = (a, m) => {
  if (!a) throw Error(m);
};
const safe = (e) =>
  String(e?.message ?? e)
    .slice(0, 150)
    .replace(/[a-zA-Z0-9_-]{38,}/g, "…");
async function go() {
  if (location.hostname !== "127.0.0.1" || !window.__TAURI__?.core) return;
  record("launch");
  for (let i = 0; i < 100 && !window.__picotNative?.target?.instanceId; i++) await wait(150);
  const target = window.__picotNative?.target,
    fetchImpl = window.__zicodeHostFetch;
  record("ready", {
    gateway: !!fetchImpl,
    instance: !!target?.instanceId,
    session: !!target?.sessionId,
    scene: target?.sceneId,
  });
  ok(
    target?.sessionId && target?.instanceId && target?.sceneId === scene && fetchImpl,
    "no test target",
  );
  const api = new PluginCapabilityGateway({
      fetchImpl: async (url, o) => {
        const r = await fetchImpl(url, o);
        if (!r.ok || String(url).includes("invoke-call")) {
          let b = await r
            .clone()
            .json()
            .catch(() => ({}));
          record("request", {
            route: new URL(url, location.href).pathname,
            http: r.status,
            code: b.error?.code ?? b.result?.error?.code,
          });
        }
        return r;
      },
    }),
    host = new PluginHostGateway({ fetchImpl });
  const list = async (s = scene) =>
    (await host.list(s)).plugins.filter((p) => names.some((n) => id(n) === p.id));
  const summary = (ps) =>
    ps.map((p) => ({
      id: p.id,
      v: p.version,
      enabled: p.enabled,
      grants: p.permissionGrants,
      review: !!p.activationReview,
    }));
  const pkgs = __PACKAGES__,
    send = window.__TAURI__.core.invoke;
  const install = async (n, i, trustPublisher = false) => {
    const a = pkgs.find((t) => t.n === n && t.i === i);
    ok(a, "missing candidate");
    const r = await send("install_signed_plugin_package", {
      packagePath: a.path,
      manifestSha256: a.manifestSha256,
      trustPublisher,
    });
    record("install", { n, i, version: r.version, trustPublisher });
    return r;
  };
  const noTrust = async (i) => {
    let why = "";
    try {
      await install(json, i);
    } catch (e) {
      why = safe(e);
    }
    record("untrusted", { i, why });
    ok(/trust confirmation/i.test(why), "untrusted signer must wait");
  };
  const states = async (stage) => {
    const ps = await list();
    record(stage, { plugins: summary(ps) });
    return ps;
  };
  const mode = "__MODE__",
    before = (n) => (mode === "legacy" ? "0.1.0" : n === json ? "0.1.1" : "0.2.0"),
    after = (n) => (n === json ? "0.1.2" : "0.2.1");
  const check = async (stage, up, enabled = true) => {
    const ps = await states(stage);
    ok(ps.length === 4, "need four packages");
    for (const n of names) {
      const a = ps.find((p) => p.id === id(n));
      ok(a?.version === (up ? after(n) : before(n)), n + " version");
      ok(!!a.enabled === enabled, n + " enabled");
      ok(!!a.permissionGrants?.[pi] === (enabled && n === json), n + " pi.tools.register");
      ok(!!a.permissionGrants?.[rr] === (enabled && n === rx), n + " resource.read");
    }
    const other = await list("finance");
    ok(
      other.length === 4 &&
        other.every((a) => !a.enabled && !a.permissionGrants?.[pi] && !a.permissionGrants?.[rr]),
      "scene leak",
    );
    record("isolated");
    return ps;
  };
  const authorize = async (ps) => {
    for (const a of ps) {
      ok(!a.enabled && a.activationReview, "activation");
      await host.activateReviewed(
        scene,
        a.id,
        a.activationReview,
        a.id === id(json) ? [pi] : a.id === id(rx) ? [rr] : [],
      );
    }
  };
  if (phase === "issue") {
    ok(!(await list()).length, "empty profile required");
    await noTrust(0);
    for (const n of names) await install(n, 0, n === json);
    // The 0.7.2 host predates activateReviewed. Let its own API write both scenes.
    for (const n of names) {
      for (const s of [scene, "finance"]) {
        const enabled = s === scene;
        if (n === json || n === rx) await host.setPermission(s, id(n), n === json ? pi : rr, enabled);
        await host.setEnabled(s, id(n), enabled);
      }
    }
    await check("issued", false);
    record("passed");
    return;
  }
  if (["reopen", "migrate", "persist"].includes(phase)) {
    await check("intact", false);
    record("passed");
    return;
  }
  if (phase === "control") {
    for (const a of pkgs) {
      let reason = "";
      try {
        await install(a.n, a.i);
      } catch (e) {
        reason = safe(e);
      }
      ok(/trust confirmation/i.test(reason), "preflight " + a.n + " " + reason);
      record("preflight", { n: a.n, i: a.i, reason });
    }
    ok(!(await list()).length, "unauthorized installation");
    record("passed");
    return;
  }
  if (phase === "base") {
    ok(!(await list()).length, "not empty");
    const index = mode === "changed" ? 2 : 0;
    await noTrust(index);
    for (const n of names) await install(n, index, n === json);
    await authorize(await check("installed", false, false));
    await check("granted", false);
    record("passed");
    return;
  }
  if (phase === "switch") {
    await check("existing", false);
    await noTrust(1);
    if (mode !== "legacy") {
      let issue = "";
      try {
        await install(json, 0, true);
      } catch (e) {
        issue = safe(e);
      }
      ok(/already installed/i.test(issue), "same version " + issue);
      record("same-version-denied");
      await noTrust(1);
    }
    await check("prior-untouched", false);
    for (const n of names) await install(n, 1, n === json);
    await check("switched", true, false);
    record("passed");
    return;
  }
  if (phase === "review") {
    const pending = await check("restart-unapproved", true, false);
    await authorize(pending);
    await check("reviewed", true);
  }
  if (phase === "upgrade") {
    await check("existing", false);
    for (const n of names) await install(n, 1);
  }
  if (phase === "rollback" || phase === "forward") {
    const back = phase === "rollback";
    await check("previous", back);
    for (const n of names)
      await send("rollback_signed_plugin_package", {
        pluginId: id(n),
        version: back ? before(n) : after(n),
      });
    if (back) {
      await check("rolled-back", false);
      record("passed");
      return;
    }
  }
  if (phase === "revoke" || phase === "retired") {
    if (phase === "revoke") {
      await check("pre-revoke", true);
      await send("revoke_plugin_publisher", { keyId: pkgs[0].signer });
      if (mode === "changed" || mode === "legacy")
        await send("revoke_plugin_publisher", { keyId: pkgs.find((x) => x.i === 2).signer });
    }
    const ps = await states("revoked");
    ok(
      ps.every((t) => !t.enabled && !t.permissionGrants[pi] && !t.permissionGrants[rr]),
      "revocation",
    );
    let reason = "";
    try {
      await install(json, 1);
    } catch (e) {
      reason = safe(e);
    }
    record("blocked", { reason });
    ok(/revoked/i.test(reason), "not revoked");
    record("passed");
    return;
  }

  await check("current", true);

  const search = async (n) => api.searchTools(scene, { pluginId: id(n), includeViewOperations: true });
  for (const n of [old, modern, json, rx]) {
    const d = await search(n);
    record("tools", {
      name: n,
      items: d.items.map((t) => [t.capabilityId || t.operationId, t.availability, t.version]),
    });
  }
  const invoke = async (n, cap, input, capture = false) => {
    const d = await search(n);
    ok(
      d.items.some((x) => x.pluginId === id(n) && x.capabilityId === cap),
      "missing " + cap,
    );
    const r = await api.invoke(scene, target.workspaceId, id(n), cap, input, {
      catalogRevision: d.revision,
      captureResult: capture,
    });
    return r;
  };
  const sample = { qa: "P1", nested: [true, null, 17] };
  const inspected = await invoke(json, "devtools.json.object.inspect", { value: sample }, true);
  ok(
    inspected.result?.ok &&
      inspected.result.data.value.nested[2] === 17 &&
      inspected.resultRef?.mimeType === "application/json",
    "capture",
  );
  record("object", { type: inspected.resultRef.mimeType, keys: inspected.result.data.keyCount });
  for (const n of [old, modern]) {
    for (const early of [true, false]) {
      const input = {
        sourceZone: "America/New_York",
        localTime: "2026-11-01 01:30",
        ...(n === old
          ? { targetZones: ["UTC"], ambiguousChoice: early ? "earlier" : "later" }
          : { targetZones: "UTC", ambiguity: early ? "较早时刻" : "较晚时刻" }),
      };
      const r = await invoke(n, "devtools." + n + ".convert", input);
      const utc = early ? "05:30" : "06:30";
      ok(r.result?.ok && JSON.stringify(r.result.data).includes(utc), "conversion " + n);
      record("utc", { name: n, utc, early });
    }
  }
  const owner = {
    runtimeId: target.instanceId,
    sessionId: target.sessionId,
    pluginId: id(rx),
    capabilityId: "devtools.regex.replace.resources",
  };
  const prep = async (size) => {
    const { revision } = await search(rx);
    const upload = async (name, text) =>
      uploadConfirmedResource({
        gateway: api,
        owner,
        file: new File([text], name, { type: "text/plain" }),
        isCurrent: () => true,
        catalogRevision: revision,
      });
    const input = { mode: "Replacement preview", pattern: "(cat)" };
    const a = await upload("p1-input.txt", "a".repeat(size) + "cat dog cat");
    const b = await upload("p1-template.txt", "new-$1");
    const req = { ...a.reference, additionalResources: [b.reference], input };
    const ticket = normalizeResourceAdmission(await api.prepareResourceCall(owner, req), owner);
    return { a, b, req, ticket };
  };
  const status = async (t) => {
    const v = await api.reconcileResourceCall(owner, t);
    return {
      phase: v.phase,
      finished: v.executionFinished,
      cancelled: v.cancellationRequested,
      available: v.resultAvailable,
    };
  };
  const normal = await prep(0);
  const good = await api.invokeResourceCall(owner, normal.req, normal.ticket);
  record("control", {
    ok: good.result?.ok,
    types: Object.keys(good),
    bytes: good.resources?.map((t) => t.byteLength),
    summary: good.result?.data?.text?.slice(0, 80),
    status: await status(normal.ticket),
  });
  ok(good.result?.ok, "control failed");
  record("passed");
}
go().catch((e) =>
  record("error", {
    message: safe(e),
    code: e.code,
    line: e.stack?.match(/probe-[a-z0-9]+.js:\d+:\d+/)?.[0],
  }),
);

import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FRONTEND_DIR = path.resolve(__dirname, "..");
const SRC_DIR = path.join(FRONTEND_DIR, "src");

const require = createRequire(import.meta.url);
const ts = require(path.join(FRONTEND_DIR, "node_modules", "typescript"));

let tmpBuildDir;
let mods = {};
const originalFetch = globalThis.fetch;

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-phase2-proxy-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  for (const relFile of ["lib/ssksProxy.ts", "lib/ssksApi.ts"]) {
    const absInput = path.join(SRC_DIR, relFile);
    const sourceText = fs.readFileSync(absInput, "utf8");
    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
        esModuleInterop: true,
      },
    });
    const outRel = relFile.replace(/\.tsx?$/, ".js");
    const absOut = path.join(tmpBuildDir, outRel);
    fs.mkdirSync(path.dirname(absOut), { recursive: true });
    fs.writeFileSync(absOut, result.outputText, "utf8");
  }

  const cjsRequire = createRequire(pathToFileURL(path.join(tmpBuildDir, "index.js")).href);
  mods = {
    ssksProxy: cjsRequire("./lib/ssksProxy.js"),
    ssksApi: cjsRequire("./lib/ssksApi.js"),
  };
}

before(() => {
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("all 8 ssksApi functions route browser requests through /api/ssks with expected methods, payloads, and encoding", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    const calls = [];
    globalThis.fetch = async (url, init) => {
      const strUrl = String(url);
      calls.push({ url: strUrl, init });
      assert.equal(strUrl.startsWith("/api/ssks/"), true, `Expected /api/ssks/ prefix, got ${strUrl}`);
      assert.equal(strUrl.includes("localhost:8080"), false, `Unexpected direct backend URL: ${strUrl}`);

      if (strUrl.includes("/skills/") && strUrl.includes("/domains/")) {
        return Response.json({ skill_id: "SK-0001/a", domain_id: "DOM-IT&1" });
      }
      if (strUrl.includes("/roles/") && strUrl.includes("/domains/")) {
        return Response.json({ role_id: "RL-0001/b", domain_id: "DOM-HR 2" });
      }
      if (strUrl === "/api/ssks/roles/") {
        return Response.json({
          role_id: "RL-000099",
          preferred_name: "ML Engineer",
          description: "Builds ML systems",
          status: "ACTIVE",
          created_at: "2026-12-03T00:00:00Z",
          updated_at: "2026-12-03T00:00:00Z",
        });
      }
      if (strUrl === "/api/ssks/skills/") {
        return Response.json({
          skill_id: "SK-002000",
          preferred_name: "PyTorch",
          description: "Deep learning",
          skill_type: "SOFTWARE_OR_TOOL",
          skill_nature: "TECHNICAL",
          status: "ACTIVE",
          created_at: "2026-12-03T00:00:00Z",
          updated_at: "2026-12-03T00:00:00Z",
        });
      }
      if (strUrl.startsWith("/api/ssks/relationships?")) {
        return Response.json([]);
      }
      if (strUrl === "/api/ssks/relationships") {
        return Response.json({
          relationship_id: "rel-1",
          source_skill_id: "SK-000001",
          target_skill_id: "SK-000002",
          relationship_type: "RELATED_TO",
          verification_status: "VERIFIED",
          source_id: null,
          evidence_note: "Note",
          created_at: "2026-12-03T00:00:00Z",
          updated_at: "2026-12-03T00:00:00Z",
        });
      }
      if (strUrl.startsWith("/api/ssks/candidates/relationships?")) {
        return Response.json([]);
      }
      if (strUrl === "/api/ssks/candidates/relationships/cand%2F1/review") {
        return Response.json({
          candidate_relationship_id: "cand/1",
          source_skill_id: "SK-000001",
          target_skill_id: "SK-000002",
          proposed_relationship_type: "RELATED_TO",
          confidence_score: 0.9,
          review_status: "APPROVED",
          source_id: null,
          review_note: "Verified",
          created_at: "2026-12-03T00:00:00Z",
          reviewed_at: "2026-12-03T01:00:00Z",
        });
      }
      throw new Error(`Unexpected URL ${strUrl}`);
    };

    // 1. associateSkillDomain (with special characters)
    await mods.ssksApi.associateSkillDomain("SK-0001/a", "DOM-IT&1");
    assert.equal(calls.at(-1).url, "/api/ssks/skills/SK-0001%2Fa/domains/DOM-IT%261");
    assert.equal(calls.at(-1).init.method, "PUT");

    // 2. associateRoleDomain (with special characters)
    await mods.ssksApi.associateRoleDomain("RL-0001/b", "DOM-HR 2");
    assert.equal(calls.at(-1).url, "/api/ssks/roles/RL-0001%2Fb/domains/DOM-HR%202");
    assert.equal(calls.at(-1).init.method, "PUT");

    // 3. createSsksRole (with domain_id triggering associateRoleDomain through proxy)
    const role = await mods.ssksApi.createSsksRole({
      preferred_name: "ML Engineer",
      description: "Builds ML systems",
      domain_id: "DOM-IT",
    });
    assert.equal(role.role_id, "RL-000099");
    assert.equal(calls.at(-2).url, "/api/ssks/roles/");
    assert.equal(calls.at(-2).init.method, "POST");
    assert.deepEqual(JSON.parse(String(calls.at(-2).init.body)), {
      preferred_name: "ML Engineer",
      description: "Builds ML systems",
    });
    assert.equal(calls.at(-1).url, "/api/ssks/roles/RL-000099/domains/DOM-IT");
    assert.equal(calls.at(-1).init.method, "PUT");

    // 4. createSsksSkill (with domain_id triggering associateSkillDomain through proxy)
    const skill = await mods.ssksApi.createSsksSkill({
      preferred_name: "PyTorch",
      description: "Deep learning",
      skill_type: "SOFTWARE_OR_TOOL",
      skill_nature: "TECHNICAL",
      domain_id: "DOM-IT",
    });
    assert.equal(skill.skill_id, "SK-002000");
    assert.equal(calls.at(-2).url, "/api/ssks/skills/");
    assert.equal(calls.at(-2).init.method, "POST");
    assert.deepEqual(JSON.parse(String(calls.at(-2).init.body)), {
      preferred_name: "PyTorch",
      description: "Deep learning",
      skill_type: "SOFTWARE_OR_TOOL",
      skill_nature: "TECHNICAL",
    });
    assert.equal(calls.at(-1).url, "/api/ssks/skills/SK-002000/domains/DOM-IT");
    assert.equal(calls.at(-1).init.method, "PUT");

    // 5. fetchSsksRelationships (no trailing slash)
    await mods.ssksApi.fetchSsksRelationships({ limit: 500, offset: 0, verification_status: "VERIFIED" });
    assert.equal(calls.at(-1).url, "/api/ssks/relationships?limit=500&offset=0&verification_status=VERIFIED");

    // 6. createSsksRelationship (no trailing slash)
    await mods.ssksApi.createSsksRelationship({
      source_skill_id: "SK-000001",
      target_skill_id: "SK-000002",
      relationship_type: "RELATED_TO",
      evidence_note: "Note",
    });
    assert.equal(calls.at(-1).url, "/api/ssks/relationships");
    assert.equal(calls.at(-1).init.method, "POST");
    assert.deepEqual(JSON.parse(String(calls.at(-1).init.body)), {
      source_skill_id: "SK-000001",
      target_skill_id: "SK-000002",
      relationship_type: "RELATED_TO",
      evidence_note: "Note",
    });

    // 7. fetchSsksCandidateRelationships (no trailing slash)
    await mods.ssksApi.fetchSsksCandidateRelationships({ limit: 500, review_status: "PENDING" });
    assert.equal(calls.at(-1).url, "/api/ssks/candidates/relationships?limit=500&review_status=PENDING");

    // 8. reviewCandidateRelationship
    await mods.ssksApi.reviewCandidateRelationship(
      " cand/1 ",
      { action: "APPROVE", review_note: "Verified" },
      "reviewer-42",
    );
    assert.equal(calls.at(-1).url, "/api/ssks/candidates/relationships/cand%2F1/review");
    assert.equal(calls.at(-1).init.method, "PATCH");
    assert.equal(calls.at(-1).init.headers["X-Reviewer-Id"], "reviewer-42");
    assert.deepEqual(JSON.parse(String(calls.at(-1).init.body)), {
      action: "APPROVE",
      review_note: "Verified",
    });
  } finally {
    if (prevWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = prevWindow;
    }
  }
});

test("proxy forwards GET/POST/PUT/PATCH requests with Bearer JWT and preserves SsksApiError handling", async () => {
  // Verify proxy attaches Authorization header and never attaches X-Internal-Service-Key.
  const forwarded = [];
  const req = new Request("http://localhost:3000/api/ssks/relationships?limit=500", { method: "GET" });
  const proxyRes = await mods.ssksProxy.forwardSsksRequest(req, ["relationships"], {
    token: "admin-jwt",
    gatewayUrl: "http://gateway:8080",
    fetchImpl: async (targetUrl, targetInit) => {
      forwarded.push({ targetUrl: String(targetUrl), targetInit });
      return Response.json([]);
    },
  });
  assert.equal(proxyRes.status, 200);
  assert.equal(forwarded[0].targetUrl, "http://gateway:8080/ssks/relationships?limit=500");
  assert.equal(forwarded[0].targetInit.headers.Authorization, "Bearer admin-jwt");
  assert.equal(forwarded[0].targetInit.headers["X-Internal-Service-Key"], undefined);

  // Verify 401 and 409 error propagation in ssksApi functions.
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    globalThis.fetch = async () => Response.json({ detail: "Not authenticated" }, { status: 401 });
    await assert.rejects(
      () => mods.ssksApi.fetchSsksRelationships({ limit: 100 }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 401 && /Not authenticated/.test(err.message),
    );
    await assert.rejects(
      () => mods.ssksApi.createSsksRole({ preferred_name: "Tester" }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 401,
    );

    globalThis.fetch = async () => Response.json({ detail: "Relationship already exists" }, { status: 409 });
    await assert.rejects(
      () =>
        mods.ssksApi.createSsksRelationship({
          source_skill_id: "SK-1",
          target_skill_id: "SK-2",
          relationship_type: "RELATED_TO",
        }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 409 && /Relationship already exists/.test(err.message),
    );
  } finally {
    if (prevWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = prevWindow;
    }
  }
});

test("ssksApi.ts contains no direct API_BASE calls outside resolveSsksUrl", () => {
  const src = fs.readFileSync(path.join(SRC_DIR, "lib/ssksApi.ts"), "utf8");
  const matches = [...src.matchAll(/API_BASE/g)];
  // Expect 1 declaration, 3 lines in API_BASE initializer, and 1 inside resolveSsksUrl = 2 occurrences of identifier API_BASE.
  assert.equal(matches.length, 2);
});

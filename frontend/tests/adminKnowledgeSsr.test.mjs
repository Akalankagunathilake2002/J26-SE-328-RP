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
const React = require(path.join(FRONTEND_DIR, "node_modules", "react"));
const ReactDOMServer = require(path.join(FRONTEND_DIR, "node_modules", "react-dom/server"));

let tmpBuildDir;
let mods = {};
let mockSessionToken = "test-admin-jwt";
const originalFetch = globalThis.fetch;

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-phase1-ssr-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  const srcNodeModules = path.join(FRONTEND_DIR, "node_modules");
  for (const [pkg, target] of [
    ["react", path.join(srcNodeModules, "react")],
    ["react/jsx-runtime", path.join(srcNodeModules, "react", "jsx-runtime.js")],
    ["react-dom", path.join(srcNodeModules, "react-dom")],
    ["react-dom/server", path.join(srcNodeModules, "react-dom", "server.node.js")],
    ["lucide-react", path.join(srcNodeModules, "lucide-react")],
  ]) {
    const outFile = path.join(tmpBuildDir, "node_modules", `${pkg}.js`);
    fs.mkdirSync(path.dirname(outFile), { recursive: true });
    fs.writeFileSync(outFile, `module.exports = require(${JSON.stringify(target)});`);
  }

  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules", "server-only.js"),
    "module.exports = {};",
  );
  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "headers.js"),
    `module.exports = {
      cookies: async () => ({
        get: (name) => (name === "session" && globalThis.__TEST_SESSION_TOKEN__ ? { value: globalThis.__TEST_SESSION_TOKEN__ } : undefined),
      }),
    };`,
  );
  fs.writeFileSync(
    path.join(nextDir, "link.js"),
    `const React = require("react");
     module.exports = function Link(props) {
       return React.createElement("a", { href: props.href, className: props.className }, props.children);
     };
     module.exports.default = module.exports;`,
  );

  const authOut = path.join(tmpBuildDir, "lib", "auth.js");
  fs.mkdirSync(path.dirname(authOut), { recursive: true });
  fs.writeFileSync(
    authOut,
    `module.exports = {
      SESSION_COOKIE: "session",
      requireAdmin: async () => ({ id: "admin-1", full_name: "Admin User", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" }),
    };`,
  );

  const filesToCompile = [
    "lib/ssksProxy.ts",
    "lib/ssksApi.ts",
    "lib/ssksServer.ts",
    "components/admin/ui/tokens.ts",
    "components/admin/ui/buttonStyles.ts",
    "components/admin/ui/Button.tsx",
    "components/admin/ui/StatusBadge.tsx",
    "components/admin/ui/PageHeader.tsx",
    "components/admin/ui/SectionHeader.tsx",
    "components/admin/ui/LoadingState.tsx",
    "components/admin/ui/EmptyState.tsx",
    "components/admin/ui/ErrorState.tsx",
    "components/admin/ui/paginationUtils.ts",
    "components/admin/ui/Pagination.tsx",
    "components/admin/ui/SearchFilterBar.tsx",
    "components/admin/ui/DataTable.tsx",
    "components/admin/ui/ConfirmationModal.tsx",
    "components/admin/ui/index.ts",
    "components/admin/knowledge/EmbeddingManagementSection.tsx",
    "components/admin/SharedKnowledgeView.tsx",
    "app/admin/knowledge/page.tsx",
  ];

  for (const relFile of filesToCompile) {
    const absInput = path.join(SRC_DIR, relFile);
    const sourceText = fs.readFileSync(absInput, "utf8");
    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
        allowSyntheticDefaultImports: true,
      },
    });
    const outRel = relFile.replace(/\.tsx?$/, ".js");
    const absOut = path.join(tmpBuildDir, outRel);
    fs.mkdirSync(path.dirname(absOut), { recursive: true });

    const depth = relFile.split("/").length - 1;
    const relPrefix = depth === 0 ? "./" : "../".repeat(depth);
    const rewritten = result.outputText.replace(/require\("@\/([^"]+)"\)/g, `require("${relPrefix}$1")`);
    fs.writeFileSync(absOut, rewritten, "utf8");
  }

  const cjsRequire = createRequire(pathToFileURL(path.join(tmpBuildDir, "index.js")).href);
  mods = {
    ssksProxy: cjsRequire("./lib/ssksProxy.js"),
    ssksApi: cjsRequire("./lib/ssksApi.js"),
    ssksServer: cjsRequire("./lib/ssksServer.js"),
    SharedKnowledgeView: cjsRequire("./components/admin/SharedKnowledgeView.js").SharedKnowledgeView,
    AdminKnowledgePage: cjsRequire("./app/admin/knowledge/page.js").default,
  };
}

function makeDomains() {
  return [
    { domain_id: "DOM-IT", name: "Information Technology", code: "IT", description: "IT skills", status: "ACTIVE" },
    { domain_id: "DOM-HR", name: "Human Resources", code: "HR", description: "HR skills", status: "ACTIVE" },
  ];
}

function makeRoles(count, start = 1) {
  return Array.from({ length: count }, (_, idx) => {
    const num = start + idx;
    return {
      role_id: `RL-${String(num).padStart(6, "0")}`,
      preferred_name: `Role ${num}`,
      description: `Description ${num}`,
      status: "ACTIVE",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
  });
}

function makeSkills(count, start = 1) {
  return Array.from({ length: count }, (_, idx) => {
    const num = start + idx;
    return {
      skill_id: `SK-${String(num).padStart(6, "0")}`,
      preferred_name: `Skill ${num}`,
      description: `Description ${num}`,
      skill_type: "KNOWLEDGE",
      skill_nature: "TECHNICAL",
      status: "ACTIVE",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
  });
}

function makeRelationships(count, start = 1) {
  return Array.from({ length: count }, (_, idx) => {
    const num = start + idx;
    return {
      relationship_id: `00000000-0000-4000-8000-${String(num).padStart(12, "0")}`,
      source_skill_id: `SK-${String(num).padStart(6, "0")}`,
      target_skill_id: `SK-${String(num + 1).padStart(6, "0")}`,
      relationship_type: "RELATED_TO",
      verification_status: "VERIFIED",
      source_id: null,
      evidence_note: "Verified",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
  });
}

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = mockSessionToken;
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("SSR helpers forward session JWT (no internal service key) and paginate all roles, skills, and relationships", async () => {
  globalThis.__TEST_SESSION_TOKEN__ = "jwt-session-abc";
  const allRoles = makeRoles(595);
  const allSkills = makeSkills(1847);
  const allRels = makeRelationships(525);
  const calls = [];

  globalThis.fetch = async (url, init) => {
    const parsed = new URL(String(url));
    calls.push({ path: parsed.pathname + parsed.search, headers: init?.headers ?? {} });
    const limit = Number(parsed.searchParams.get("limit") ?? "500");
    const offset = Number(parsed.searchParams.get("offset") ?? "0");

    assert.equal(limit, parsed.pathname === "/ssks/domains/" ? 500 : 500);

    if (parsed.pathname === "/ssks/domains/") {
      return Response.json(makeDomains());
    }
    if (parsed.pathname === "/ssks/roles/") {
      return Response.json(allRoles.slice(offset, offset + limit));
    }
    if (parsed.pathname === "/ssks/skills/") {
      // Overlap one record across boundary to verify ID deduplication.
      if (offset === 500) {
        return Response.json([allSkills[499], ...allSkills.slice(500, 999)]);
      }
      if (offset === 1000) {
        return Response.json(allSkills.slice(999, 1499));
      }
      if (offset === 1500) {
        return Response.json(allSkills.slice(1499));
      }
      return Response.json(allSkills.slice(offset, offset + limit));
    }
    if (parsed.pathname === "/ssks/relationships") {
      return Response.json(allRels.slice(offset, offset + limit));
    }
    return new Response("Not found", { status: 404 });
  };

  const [domains, roles, skills, rels] = await Promise.all([
    mods.ssksServer.fetchServerSsksDomains(),
    mods.ssksServer.fetchServerSsksRolesAll(),
    mods.ssksServer.fetchServerSsksSkillsAll(),
    mods.ssksServer.fetchServerSsksRelationshipsAll(),
  ]);

  assert.equal(domains.length, 2);
  assert.equal(roles.length, 595);
  assert.equal(skills.length, 1847);
  assert.equal(rels.length, 525);
  assert.equal(new Set(skills.map((s) => s.skill_id)).size, 1847);

  for (const call of calls) {
    assert.equal(call.headers.Authorization, "Bearer jwt-session-abc");
    assert.equal(call.headers["X-Internal-Service-Key"], undefined);
  }
  assert.ok(calls.some((c) => c.path === "/ssks/relationships?limit=500&offset=0"));
  assert.ok(calls.some((c) => c.path === "/ssks/relationships?limit=500&offset=500"));
});

test("SSR helpers handle empty datasets and reject when a later page or auth fails", async () => {
  globalThis.__TEST_SESSION_TOKEN__ = "jwt-session-abc";
  globalThis.fetch = async () => Response.json([]);

  assert.deepEqual(await mods.ssksServer.fetchServerSsksDomains(), []);
  assert.deepEqual(await mods.ssksServer.fetchServerSsksRolesAll(), []);
  assert.deepEqual(await mods.ssksServer.fetchServerSsksSkillsAll(), []);
  assert.deepEqual(await mods.ssksServer.fetchServerSsksRelationshipsAll(), []);

  // Fail on page 2 of skills: must throw instead of returning incomplete first 500 records.
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    const offset = Number(parsed.searchParams.get("offset") ?? "0");
    if (offset === 0) return Response.json(makeSkills(500));
    return Response.json({ detail: "Internal error" }, { status: 500 });
  };
  await assert.rejects(() => mods.ssksServer.fetchServerSsksSkillsAll(), /500/);

  // Missing session cookie must fail as 401 rather than returning [].
  globalThis.__TEST_SESSION_TOKEN__ = "";
  await assert.rejects(() => mods.ssksServer.fetchServerSsksDomains(), /401/);
  await assert.rejects(() => mods.ssksServer.fetchServerSsksRolesAll(), /401/);
});

test("AdminKnowledgePage preserves successful sections when one fails and reports auth errors clearly", async () => {
  globalThis.__TEST_SESSION_TOKEN__ = "jwt-session-abc";
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/domains/") {
      return Response.json({ detail: "Not authenticated" }, { status: 401 });
    }
    if (parsed.pathname === "/ssks/roles/") {
      return Response.json(makeRoles(3));
    }
    if (parsed.pathname === "/ssks/skills/") {
      return Response.json(makeSkills(4));
    }
    if (parsed.pathname === "/ssks/relationships") {
      return Response.json(makeRelationships(2));
    }
    if (parsed.pathname === "/ssks/candidates/entities") {
      return Response.json([{ candidate_entity_id: "ce-1" }]);
    }
    if (parsed.pathname === "/ssks/candidates/relationships") {
      return Response.json([{ candidate_relationship_id: "cr-1" }, { candidate_relationship_id: "cr-2" }]);
    }
    return new Response("Not found", { status: 404 });
  };

  const element = await mods.AdminKnowledgePage();
  const html = ReactDOMServer.renderToStaticMarkup(element);

  // Errored domains card shows Unavailable + authentication error, NOT fabricated zero.
  assert.match(html, /Unavailable/);
  assert.match(html, /Authentication failed while loading SSKS overview data/);

  // Healthy metrics retain real backend counts without inventing fallback numbers.
  const metrics = element.props.initialMetrics;
  assert.equal(metrics.domains.count, null);
  assert.equal(metrics.roles.count, 3);
  assert.equal(metrics.skills.count, 4);
  assert.equal(metrics.relationships.count, 2);
  assert.equal(metrics.pendingCandidateEntities.count, 1);
  assert.equal(metrics.pendingCandidateRelationships.count, 2);
});

test("SharedKnowledgeView renders overview metrics, zero counts cleanly, and management navigation cards", () => {
  const populatedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.SharedKnowledgeView, {
      initialMetrics: {
        domains: { count: 2, secondaryLabel: "2 active domain(s)" },
        roles: { count: 2, secondaryLabel: "2 active role(s)" },
        skills: { count: 4, secondaryLabel: "4 active skill(s)" },
        relationships: { count: 1, secondaryLabel: "1 total recorded link(s)" },
        pendingCandidateEntities: { count: 3, secondaryLabel: "Awaiting admin entity triage" },
        pendingCandidateRelationships: { count: 2, secondaryLabel: "Awaiting ontology verification" },
      },
    }),
  );
  assert.match(populatedHtml, /Shared <em class="text-\[#5b3df5\]">Knowledge<\/em>/);
  assert.match(populatedHtml, /Manage Domains/);
  assert.match(populatedHtml, /Manage Skills/);
  assert.match(populatedHtml, /Manage Roles/);
  assert.match(populatedHtml, /Manage Relationships/);

  const zeroHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.SharedKnowledgeView, {
      initialMetrics: {
        domains: { count: 0, secondaryLabel: "0 active domain(s)" },
        roles: { count: 0, secondaryLabel: "0 active role(s)" },
        skills: { count: 0, secondaryLabel: "0 active skill(s)" },
        relationships: { count: 0, secondaryLabel: "0 total recorded link(s)" },
        pendingCandidateEntities: { count: 0, secondaryLabel: "Awaiting admin entity triage" },
        pendingCandidateRelationships: { count: 0, secondaryLabel: "Awaiting ontology verification" },
      },
    }),
  );
  assert.match(zeroHtml, /0 domain\(s\)/);
  assert.doesNotMatch(zeroHtml, /hard-shadow/);
});

test("createSsksDomain routes browser requests through /api/ssks/domains/ and forwards auth via proxy", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    const captured = [];
    globalThis.fetch = async (url, init) => {
      captured.push({ url: String(url), init });
      const parsedBody = JSON.parse(String(init.body));
      assert.deepEqual(parsedBody, {
        name: "Agriculture",
        code: "AGR",
        description: "Farming and agritech skills",
      });
      assert.equal("domain_id" in parsedBody, false);
      return Response.json(
        {
          domain_id: "DOM-AGR",
          name: "Agriculture",
          code: "AGR",
          description: "Farming and agritech skills",
          status: "ACTIVE",
        },
        { status: 201 },
      );
    };

    const created = await mods.ssksApi.createSsksDomain({
      name: "Agriculture",
      code: "AGR",
      description: "Farming and agritech skills",
    });

    assert.equal(captured.length, 1);
    assert.equal(captured[0].url, "/api/ssks/domains/");
    assert.equal(captured[0].init.method, "POST");
    assert.equal(created.domain_id, "DOM-AGR");
    assert.equal(created.code, "AGR");

    // Verify Next.js proxy forwards POST /api/ssks/domains/ with Bearer JWT to gateway /ssks/domains/.
    const proxiedCalls = [];
    const req = new Request("http://localhost:3000/api/ssks/domains/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Agriculture", code: "AGR" }),
    });
    const proxyRes = await mods.ssksProxy.forwardSsksRequest(req, ["domains"], {
      token: "admin-session-jwt",
      gatewayUrl: "http://gateway:8080",
      fetchImpl: async (targetUrl, targetInit) => {
        proxiedCalls.push({ targetUrl: String(targetUrl), targetInit });
        return Response.json({ domain_id: "DOM-AGR", name: "Agriculture", code: "AGR", status: "ACTIVE" }, { status: 201 });
      },
    });
    assert.equal(proxyRes.status, 201);
    assert.equal(proxiedCalls[0].targetUrl, "http://gateway:8080/ssks/domains/");
    assert.equal(proxiedCalls[0].targetInit.headers.Authorization, "Bearer admin-session-jwt");
  } finally {
    if (prevWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = prevWindow;
    }
  }
});

test("createSsksDomain surfaces 401 authentication errors and 409 duplicate domain code errors clearly", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    globalThis.fetch = async () => Response.json({ detail: "Not authenticated" }, { status: 401 });
    await assert.rejects(
      () => mods.ssksApi.createSsksDomain({ name: "Agriculture", code: "AGR" }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 401 && /Not authenticated/.test(err.message),
    );

    globalThis.fetch = async () => Response.json({ detail: "Domain code already exists" }, { status: 409 });
    await assert.rejects(
      () => mods.ssksApi.createSsksDomain({ name: "Agriculture", code: "AGR" }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 409 && /Domain code already exists/.test(err.message),
    );
  } finally {
    if (prevWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = prevWindow;
    }
  }
});

test("DomainsManagementView Create Domain form enforces governed domain metadata without sector placeholders", () => {
  const viewSource = fs.readFileSync(
    path.join(SRC_DIR, "components/admin/knowledge/DomainsManagementView.tsx"),
    "utf8",
  );
  assert.doesNotMatch(viewSource, /placeholder="e\.g\. Agriculture"/);
  assert.doesNotMatch(viewSource, /placeholder="e\.g\. AGR"/);
  assert.match(viewSource, /distinct from employer industry sectors/);
  assert.doesNotMatch(viewSource, /DOM-DATA/);
  assert.doesNotMatch(viewSource, /DOM-\{CODE\}/);
});

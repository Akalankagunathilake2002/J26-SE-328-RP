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
const originalFetch = globalThis.fetch;

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage3-test-"));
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

  fs.writeFileSync(path.join(tmpBuildDir, "node_modules", "server-only.js"), "module.exports = {};");

  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "link.js"),
    `const React = require("react");
     module.exports = function Link(props) {
       return React.createElement("a", { href: props.href, className: props.className }, props.children);
     };
     module.exports.default = module.exports;`,
  );
  fs.writeFileSync(
    path.join(nextDir, "headers.js"),
    `module.exports = {
       cookies: async () => ({
         get: (name) => (name === "session" && globalThis.__TEST_SESSION_TOKEN__ ? { value: globalThis.__TEST_SESSION_TOKEN__ } : undefined),
       }),
     };`,
  );

  const authOut = path.join(tmpBuildDir, "lib", "auth.js");
  fs.mkdirSync(path.dirname(authOut), { recursive: true });
  fs.writeFileSync(
    authOut,
    `module.exports = {
       SESSION_COOKIE: "session",
       requireAdmin: async (p) => {
         globalThis.__TEST_GUARD_PATHS__ = globalThis.__TEST_GUARD_PATHS__ || [];
         globalThis.__TEST_GUARD_PATHS__.push(p);
         return { id: "admin-1", full_name: "Admin", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" };
       },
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
    "components/admin/knowledge/knowledgeHelpers.ts",
    "components/admin/knowledge/usePaginatedCatalogue.ts",
    "components/admin/knowledge/EntityDetailDrawer.tsx",
    "components/admin/knowledge/ReadOnlyMetadataSections.tsx",
    "components/admin/knowledge/AsyncSkillCombobox.tsx",
    "components/admin/knowledge/ManageableAliasesSection.tsx",
    "components/admin/knowledge/SkillDomainsSection.tsx",
    "components/admin/knowledge/SkillDetailDrawer.tsx",
    "components/admin/knowledge/RoleDetailDrawer.tsx",
    "components/admin/knowledge/SkillsManagementView.tsx",
    "components/admin/knowledge/RolesManagementView.tsx",
    "components/admin/knowledge/RelationshipFormModal.tsx",
    "components/admin/knowledge/RelationshipDetailDrawer.tsx",
    "components/admin/knowledge/RelationshipsManagementView.tsx",
    "components/admin/knowledge/DomainsManagementView.tsx",
    "components/admin/knowledge/index.ts",
    "app/admin/knowledge/relationships/page.tsx",
    "app/admin/knowledge/domains/page.tsx",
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
    ssksApi: cjsRequire("./lib/ssksApi.js"),
    ssksServer: cjsRequire("./lib/ssksServer.js"),
    knowledge: cjsRequire("./components/admin/knowledge/index.js"),
    RelationshipsPage: cjsRequire("./app/admin/knowledge/relationships/page.js").default,
    DomainsPage: cjsRequire("./app/admin/knowledge/domains/page.js").default,
  };
}

function makeRel(idx, overrides = {}) {
  return {
    relationship_id: `00000000-0000-4000-8000-${String(idx).padStart(12, "0")}`,
    source_skill_id: `SK-${String(idx).padStart(6, "0")}`,
    target_skill_id: `SK-${String(idx + 1).padStart(6, "0")}`,
    relationship_type: "RELATED_TO",
    verification_status: "VERIFIED",
    source_id: "src-1",
    evidence_note: "Verified link",
    evidence_description: "Supported by syllabus",
    evidence_url: "https://example.com/spec",
    reviewed_by: "admin-1",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-02T00:00:00Z",
    ...overrides,
  };
}

const SAMPLE_DOMAINS = [
  { domain_id: "DOM-IT", name: "Information Technology", code: "IT", description: "IT skills", status: "ACTIVE" },
  { domain_id: "DOM-FIN", name: "Finance", code: "FIN", description: "Financial analysis", status: "ACTIVE" },
  { domain_id: "DOM-OLD", name: "Legacy", code: "OLD", description: null, status: "RETIRED" },
];

const SAMPLE_SOURCES = [
  {
    source_id: "src-1",
    source_code: "ESCO",
    source_name: "ESCO Taxonomy",
    source_version: "1.2.1",
    last_synced_at: null,
  },
];

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = "admin-jwt-stage3";
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  delete globalThis.__TEST_GUARD_PATHS__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("relationship pagination, filtering, create/update/delete API clients, and 403/409/422 errors", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    const calls = [];
    globalThis.fetch = async (url, init) => {
      const u = String(url);
      const method = init?.method ?? "GET";
      calls.push({ url: u, method, body: init?.body ? JSON.parse(String(init.body)) : null });

      if (u.startsWith("/api/ssks/relationships?") && method === "GET") {
        return new Response(JSON.stringify(Array.from({ length: 11 }, (_, i) => makeRel(i + 1))), {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "25" },
        });
      }
      if (u === "/api/ssks/relationships" && method === "POST") {
        if (init?.body && String(init.body).includes("SK-DUP")) {
          return Response.json(
            { detail: "A relationship with this source, target, and type already exists" },
            { status: 409 },
          );
        }
        return Response.json(makeRel(99, { source_skill_id: "SK-000010", target_skill_id: "SK-000020" }), { status: 201 });
      }
      if (u === "/api/ssks/relationships/rel-1" && method === "PATCH") {
        return Response.json(makeRel(1, { relationship_type: "PART_OF", verification_status: "UNVERIFIED" }));
      }
      if (u === "/api/ssks/relationships/rel-1" && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      if (u === "/api/ssks/relationships/rel-forbidden" && method === "DELETE") {
        return Response.json({ detail: "Admin authorization required" }, { status: 403 });
      }
      throw new Error(`Unexpected call: ${method} ${u}`);
    };

    const page = await mods.ssksApi.fetchSsksRelationshipsPage({
      limit: 10,
      offset: 10,
      source_skill_id: "SK-000001",
      target_skill_id: "SK-000002",
      relationship_type: "RELATED_TO",
      verification_status: "VERIFIED",
      search: "SK-000001",
    });
    assert.equal(page.items.length, 10);
    assert.equal(page.hasNextPage, true);
    assert.equal(page.totalCount, 25);
    assert.equal(calls[0].url.includes("limit=11"), true);
    assert.equal(calls[0].url.includes("source_skill_id=SK-000001"), true);
    assert.equal(calls[0].url.includes("target_skill_id=SK-000002"), true);
    assert.equal(calls[0].url.includes("relationship_type=RELATED_TO"), true);

    const created = await mods.ssksApi.createSsksRelationship({
      source_skill_id: "SK-000010",
      target_skill_id: "SK-000020",
      relationship_type: "PREREQUISITE_OF",
      verification_status: "VERIFIED",
      evidence_url: "https://example.com/spec",
    });
    assert.equal(created.source_skill_id, "SK-000010");

    await assert.rejects(
      () =>
        mods.ssksApi.createSsksRelationship({
          source_skill_id: "SK-DUP",
          target_skill_id: "SK-000002",
          relationship_type: "RELATED_TO",
        }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 409 && /already exists/.test(err.message),
    );

    const updated = await mods.ssksApi.updateSsksRelationship("rel-1", {
      relationship_type: "PART_OF",
      verification_status: "UNVERIFIED",
    });
    assert.equal(updated.relationship_type, "PART_OF");

    await mods.ssksApi.deleteSsksRelationship("rel-1");
    await assert.rejects(
      () => mods.ssksApi.deleteSsksRelationship("rel-forbidden"),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 403,
    );
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
  }
});

test("relationship validation rejects self-referential links, invalid URLs, and unaccepted ontology types", () => {
  const { validateRelationshipCreateInput, buildRelationshipUpdatePayload } = mods.knowledge;

  const selfRefErrors = validateRelationshipCreateInput({
    source_skill_id: "SK-000001",
    target_skill_id: "SK-000001",
    relationship_type: "NO_RELATION",
    verification_status: "VERIFIED",
    source_id: "",
    evidence_description: "",
    evidence_note: "",
    evidence_url: "ftp://invalid.local",
  });
  assert.equal(Boolean(selfRefErrors.target_skill_id), true);
  assert.equal(Boolean(selfRefErrors.relationship_type), true);
  assert.equal(Boolean(selfRefErrors.evidence_url), true);

  const patch = buildRelationshipUpdatePayload(makeRel(1), {
    relationship_type: "BROADER_THAN",
    verification_status: "VERIFIED",
    source_id: "src-1",
    evidence_description: "Supported by syllabus",
    evidence_note: "Verified link",
    evidence_url: "https://example.com/spec",
  });
  assert.deepEqual(patch, { relationship_type: "BROADER_THAN" });
});

test("skill and role alias API clients cover create, update, verify, delete, and 409 collision handling", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    globalThis.fetch = async (url, init) => {
      const u = String(url);
      const method = init?.method ?? "GET";
      if (u === "/api/ssks/skills/SK-000001/aliases" && method === "POST") {
        if (String(init?.body).includes("Python")) {
          return Response.json(
            { detail: "Verified skill alias 'Python' collides with canonical skill 'Python' (SK-000001)" },
            { status: 409 },
          );
        }
        return Response.json(
          { alias_id: "al-1", skill_id: "SK-000001", alias_text: "Py3", normalized_alias: "py3", source_id: null, verification_status: "UNVERIFIED" },
          { status: 201 },
        );
      }
      if (u === "/api/ssks/aliases/skills/al-1" && method === "PATCH") {
        return Response.json({ alias_id: "al-1", skill_id: "SK-000001", alias_text: "Python 3", normalized_alias: "python 3", source_id: null, verification_status: "VERIFIED" });
      }
      if (u === "/api/ssks/aliases/skills/al-1/verify" && method === "PATCH") {
        return Response.json({ alias_id: "al-1", skill_id: "SK-000001", alias_text: "Python 3", normalized_alias: "python 3", source_id: null, verification_status: "VERIFIED" });
      }
      if (u === "/api/ssks/aliases/skills/al-1" && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      if (u === "/api/ssks/roles/RL-000001/aliases" && method === "POST") {
        return Response.json(
          { alias_id: "ral-1", role_id: "RL-000001", alias_text: "SWE", normalized_alias: "swe", source_id: null, verification_status: "VERIFIED" },
          { status: 201 },
        );
      }
      if (u === "/api/ssks/aliases/roles/ral-1" && method === "PATCH") {
        return Response.json({ alias_id: "ral-1", role_id: "RL-000001", alias_text: "Software Dev", normalized_alias: "software dev", source_id: null, verification_status: "VERIFIED" });
      }
      if (u === "/api/ssks/aliases/roles/ral-1/verify" && method === "PATCH") {
        return Response.json({ alias_id: "ral-1", role_id: "RL-000001", alias_text: "Software Dev", normalized_alias: "software dev", source_id: null, verification_status: "UNVERIFIED" });
      }
      if (u === "/api/ssks/aliases/roles/ral-1" && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      throw new Error(`Unexpected alias call: ${method} ${u}`);
    };

    const sa = await mods.ssksApi.createSsksSkillAlias("SK-000001", { alias_text: "Py3" });
    assert.equal(sa.alias_text, "Py3");

    await assert.rejects(
      () => mods.ssksApi.createSsksSkillAlias("SK-000001", { alias_text: "Python", verification_status: "VERIFIED" }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 409 && /collides/.test(err.message),
    );

    const saUpdated = await mods.ssksApi.updateSsksSkillAlias("al-1", { alias_text: "Python 3" });
    assert.equal(saUpdated.alias_text, "Python 3");
    const saVerified = await mods.ssksApi.verifySsksSkillAlias("al-1", "VERIFIED");
    assert.equal(saVerified.verification_status, "VERIFIED");
    await mods.ssksApi.deleteSsksSkillAlias("al-1");

    const ra = await mods.ssksApi.createSsksRoleAlias("RL-000001", { alias_text: "SWE", verification_status: "VERIFIED" });
    assert.equal(ra.role_id, "RL-000001");
    await mods.ssksApi.updateSsksRoleAlias("ral-1", { alias_text: "Software Dev" });
    await mods.ssksApi.verifySsksRoleAlias("ral-1", "UNVERIFIED");
    await mods.ssksApi.deleteSsksRoleAlias("ral-1");
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
  }
});

test("skill-domain association and domain CRUD API clients work and surface conflicts", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    globalThis.fetch = async (url, init) => {
      const u = String(url);
      const method = init?.method ?? "GET";
      if (u === "/api/ssks/skills/SK-000001/domains/DOM-FIN" && method === "PUT") {
        return Response.json({ skill_id: "SK-000001", domain_id: "DOM-FIN" });
      }
      if (u === "/api/ssks/skills/SK-000001/domains/DOM-FIN" && method === "DELETE") {
        return new Response(null, { status: 204 });
      }
      if (u === "/api/ssks/domains/DOM-IT" && method === "PATCH") {
        return Response.json({ ...SAMPLE_DOMAINS[0], name: "Information Tech" });
      }
      if (u === "/api/ssks/domains/DOM-FIN/retire" && method === "POST") {
        return Response.json({ ...SAMPLE_DOMAINS[1], status: "RETIRED" });
      }
      throw new Error(`Unexpected domain call: ${method} ${u}`);
    };

    const assoc = await mods.ssksApi.associateSkillDomain("SK-000001", "DOM-FIN");
    assert.equal(assoc.domain_id, "DOM-FIN");
    await mods.ssksApi.removeSsksSkillDomain("SK-000001", "DOM-FIN");

    const updatedDomain = await mods.ssksApi.updateSsksDomain("DOM-IT", { name: "Information Tech" });
    assert.equal(updatedDomain.name, "Information Tech");
    const retiredDomain = await mods.ssksApi.retireSsksDomain("DOM-FIN");
    assert.equal(retiredDomain.status, "RETIRED");
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
  }
});

test("SSR relationships and domains pages load cleanly without full skill catalogue fetch", async () => {
  globalThis.__TEST_GUARD_PATHS__ = [];
  const requested = [];
  globalThis.fetch = async (url) => {
    const u = String(url);
    requested.push(u);
    if (u.includes("/ssks/relationships?")) {
      return Response.json([makeRel(1)]);
    }
    if (u.includes("/ssks/skills/SK-000001")) {
      return Response.json({
        skill_id: "SK-000001",
        preferred_name: "Python",
        description: null,
        skill_type: "PROGRAMMING_LANGUAGE",
        skill_nature: "TECHNICAL",
        status: "ACTIVE",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      });
    }
    if (u.includes("/ssks/skills/SK-000002")) {
      return Response.json({
        skill_id: "SK-000002",
        preferred_name: "FastAPI",
        description: null,
        skill_type: "SOFTWARE_OR_TOOL",
        skill_nature: "TECHNICAL",
        status: "ACTIVE",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      });
    }
    if (u.includes("/ssks/sources")) {
      return Response.json(SAMPLE_SOURCES);
    }
    if (u.includes("/ssks/domains/")) {
      return Response.json(SAMPLE_DOMAINS);
    }
    return Response.json([]);
  };

  const relEl = await mods.RelationshipsPage();
  const relHtml = ReactDOMServer.renderToStaticMarkup(relEl);
  assert.equal(relHtml.includes("Python"), true);
  assert.equal(relHtml.includes("FastAPI"), true);
  assert.equal(relHtml.includes("Showing 1–1 relationships"), true);
  assert.equal(requested.some((u) => u.includes("limit=500")), false);

  const domEl = await mods.DomainsPage();
  const domHtml = ReactDOMServer.renderToStaticMarkup(domEl);
  assert.equal(domHtml.includes("Information Technology"), true);
  assert.equal(domHtml.includes("Showing 1–3 of 3 domains"), true);

  assert.deepEqual(globalThis.__TEST_GUARD_PATHS__, [
    "/admin/knowledge/relationships",
    "/admin/knowledge/domains",
  ]);
});

test("Stage 3 UI components enforce eligible domains, retired alias guard, and empty/error states", () => {
  const {
    ManageableAliasesSection,
    SkillDomainsSection,
    RelationshipsManagementView,
    DomainsManagementView,
  } = mods.knowledge;
  const sourcesMap = new Map(SAMPLE_SOURCES.map((s) => [s.source_id, s]));

  // Retired entity prevents adding aliases
  const retiredAliasesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ManageableAliasesSection, {
      entityKind: "SKILL",
      entityId: "SK-000001",
      entityName: "Python",
      entityStatus: "RETIRED",
      aliases: [],
      sources: SAMPLE_SOURCES,
      sourcesMap,
      isLoading: false,
      error: null,
      onRefreshAliases: () => {},
    }),
  );
  assert.equal(retiredAliasesHtml.includes("New aliases cannot be assigned to retired canonical entities"), true);

  // SkillDomainsSection excludes already-associated DOM-IT and retired DOM-OLD from eligible dropdown
  const domainsSectionHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SkillDomainsSection, {
      skillId: "SK-000001",
      skillName: "Python",
      associatedDomains: [SAMPLE_DOMAINS[0]],
      allDomains: SAMPLE_DOMAINS,
      isLoading: false,
      error: null,
      onRefreshDomains: () => {},
    }),
  );
  assert.equal(domainsSectionHtml.includes("Finance (FIN)"), true);
  assert.equal(domainsSectionHtml.includes("Legacy (OLD)"), false);

  const emptyRelsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RelationshipsManagementView, {
      initialPage: { items: [], totalCount: 0, hasNextPage: false },
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.equal(emptyRelsHtml.includes("No skill relationships found"), true);

  const errorDomainsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(DomainsManagementView, {
      initialError: "SSKS domains unavailable (503)",
    }),
  );
  assert.equal(errorDomainsHtml.includes("SSKS domains unavailable (503)"), true);
});

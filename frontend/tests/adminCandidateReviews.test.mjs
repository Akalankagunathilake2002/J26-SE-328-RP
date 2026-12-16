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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage4-test-"));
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
         return { id: "admin-1", full_name: "Admin User", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" };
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
    "components/admin/knowledge/AsyncSkillCombobox.tsx",
    "components/admin/candidateEntityHelpers.ts",
    "components/admin/CandidateEntityApproveNewForm.tsx",
    "components/admin/CandidateEntityMapExistingForm.tsx",
    "components/admin/CandidateEntityRejectForm.tsx",
    "components/admin/CandidateEntityAiPanel.tsx",
    "components/admin/CandidateEntityDetailPanel.tsx",
    "components/admin/CandidateEntityReviewView.tsx",
    "components/admin/CandidateRefineModal.tsx",
    "components/admin/CandidateRelationshipAiPanel.tsx",
    "components/admin/CandidateRelationshipDetailDrawer.tsx",
    "components/admin/AdminCandidatesView.tsx",
    "app/admin/candidates/entities/page.tsx",
    "app/admin/candidates/page.tsx",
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
    CandidateEntityReviewView: cjsRequire("./components/admin/CandidateEntityReviewView.js").CandidateEntityReviewView,
    CandidateEntityDetailPanel: cjsRequire("./components/admin/CandidateEntityDetailPanel.js").CandidateEntityDetailPanel,
    AdminCandidatesView: cjsRequire("./components/admin/AdminCandidatesView.js").AdminCandidatesView,
    CandidateRelationshipDetailDrawer: cjsRequire("./components/admin/CandidateRelationshipDetailDrawer.js").CandidateRelationshipDetailDrawer,
    CandidateRefineModal: cjsRequire("./components/admin/CandidateRefineModal.js").CandidateRefineModal,
    AdminCandidateEntitiesPage: cjsRequire("./app/admin/candidates/entities/page.js").default,
    AdminCandidatesPage: cjsRequire("./app/admin/candidates/page.js").default,
  };
}

function makeCandidateEntity(overrides = {}) {
  return {
    candidate_entity_id: "cand-ent-1",
    entity_type: "SKILL",
    submitted_name: "GraphRAG",
    normalized_name: "graphrag",
    description: "Graph-augmented retrieval",
    proposed_skill_type: "KNOWLEDGE",
    proposed_skill_nature: "TECHNICAL",
    proposed_domain_id: "DOM-IT",
    proposed_domain_ids: ["DOM-IT"],
    source_component: "C01",
    source_reference: "job:TJ-88",
    submission_context: "Found in job posting",
    normalization_context: {
      status: "NEEDS_REVIEW",
      suggestions: [{ canonical_id: "SK-000010", preferred_name: "RAG", score: 84 }],
    },
    review_status: "PENDING",
    resolution_outcome: null,
    canonical_id: null,
    matched_entity_id: null,
    canonical_preferred_name: null,
    resolved_name: null,
    created_alias_id: null,
    review_note: null,
    submission_count: 3,
    submitted_by: null,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    reviewed_at: null,
    reviewed_by: null,
    submissions: [
      {
        submission_id: "sub-1",
        source_component: "C01",
        source_reference: "job:TJ-88",
        submission_context: "Required GraphRAG architecture",
        normalization_context: null,
        submission_method: "PIPELINE_NER",
        confidence_score: 0.89,
        model_name: "gliner-medium",
        evidence_reference: "Built GraphRAG pipeline for enterprise QA",
        submitted_by: null,
        created_at: "2026-12-01T10:00:00Z",
      },
    ],
    ...overrides,
  };
}

function makeCandidateRel(overrides = {}) {
  return {
    candidate_relationship_id: "cand-rel-1",
    source_skill_id: "SK-000001",
    target_skill_id: "SK-000002",
    proposed_relationship_type: "PREREQUISITE_OF",
    confidence_score: 0.92,
    review_status: "PENDING",
    source_id: "SRC-1",
    review_note: null,
    evidence_description: "Python fundamentals appear prior to FastAPI coursework.",
    evidence_url: "https://fastapi.tiangolo.com/",
    reviewed_by: null,
    canonical_relationship_id: null,
    canonical_relationship: null,
    created_at: "2026-12-02T12:00:00Z",
    reviewed_at: null,
    ...overrides,
  };
}

const SAMPLE_DOMAINS = [
  {
    domain_id: "DOM-IT",
    name: "Information Technology",
    code: "IT",
    description: null,
    status: "ACTIVE",
  },
];

const SAMPLE_SOURCES = [
  {
    source_id: "SRC-1",
    source_code: "ESCO",
    source_name: "European Skills Taxonomy",
    source_type: "TAXONOMY",
  },
];

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = "admin-jwt-token";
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

test("Stage 4 pages enforce requireAdmin and stay strictly separated", async () => {
  globalThis.__TEST_GUARD_PATHS__ = [];
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/candidates/entities") {
      assert.equal(parsed.searchParams.get("limit"), "11");
      assert.equal(parsed.searchParams.get("offset"), "0");
      assert.equal(parsed.searchParams.get("review_status"), "PENDING");
      return new Response(JSON.stringify([makeCandidateEntity()]), {
        status: 200,
        headers: { "Content-Type": "application/json", "X-Total-Count": "14" },
      });
    }
    if (parsed.pathname === "/ssks/candidates/relationships") {
      assert.equal(parsed.searchParams.get("limit"), "11");
      assert.equal(parsed.searchParams.get("offset"), "0");
      assert.equal(parsed.searchParams.get("review_status"), "PENDING");
      return new Response(JSON.stringify([makeCandidateRel()]), {
        status: 200,
        headers: { "Content-Type": "application/json", "X-Total-Count": "7" },
      });
    }
    if (parsed.pathname === "/ssks/skills/SK-000001") {
      return Response.json({ skill_id: "SK-000001", preferred_name: "Python", status: "ACTIVE" });
    }
    if (parsed.pathname === "/ssks/skills/SK-000002") {
      return Response.json({ skill_id: "SK-000002", preferred_name: "FastAPI", status: "ACTIVE" });
    }
    if (parsed.pathname === "/ssks/domains/") {
      return Response.json(SAMPLE_DOMAINS);
    }
    if (parsed.pathname === "/ssks/sources") {
      return Response.json(SAMPLE_SOURCES);
    }
    return new Response("Not found", { status: 404 });
  };

  const entPageEl = await mods.AdminCandidateEntitiesPage();
  const relPageEl = await mods.AdminCandidatesPage();
  assert.deepEqual(globalThis.__TEST_GUARD_PATHS__, [
    "/admin/candidates/entities",
    "/admin/candidates",
  ]);
  assert.equal(entPageEl.props.initialPage.totalCount, 14);
  assert.equal(relPageEl.props.initialPage.totalCount, 7);
  assert.equal(relPageEl.props.initialSkillNames["SK-000001"], "Python");
  assert.equal(relPageEl.props.initialSkillNames["SK-000002"], "FastAPI");

  // Verify /admin/candidates does not embed CandidateEntityReviewView
  const relViewSrc = fs.readFileSync(
    path.join(SRC_DIR, "components/admin/AdminCandidatesView.tsx"),
    "utf8",
  );
  assert.doesNotMatch(relViewSrc, /CandidateEntityReviewView/);
});

test("Stage 4 SSR pages surface 401/403 permission failures instead of hiding them", async () => {
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/candidates/relationships") {
      return new Response(JSON.stringify({ detail: "Forbidden" }), { status: 403 });
    }
    if (parsed.pathname === "/ssks/candidates/entities") {
      return new Response(JSON.stringify({ detail: "Unauthorized" }), { status: 401 });
    }
    return Response.json([]);
  };

  const entErrEl = await mods.AdminCandidateEntitiesPage();
  const relErrEl = await mods.AdminCandidatesPage();
  assert.match(entErrEl.props.initialError, /401/);
  assert.match(relErrEl.props.initialError, /403/);

  const relErrHtml = ReactDOMServer.renderToStaticMarkup(relErrEl);
  assert.match(relErrHtml, /Failed to Load Candidate Relationships/);
  assert.match(relErrHtml, /403/);
  assert.match(relErrHtml, /Try again/);
});

test("Paginated candidate API wrappers handle limit+1, X-Total-Count, and 401/403/409/422 errors", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  const urls = [];

  try {
    globalThis.fetch = async (url) => {
      urls.push(String(url));
      return new Response(
        JSON.stringify(
          Array.from({ length: 11 }, (_, idx) =>
            makeCandidateRel({ candidate_relationship_id: `rel-${idx + 1}` }),
          ),
        ),
        {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "23" },
        },
      );
    };

    const relPage = await mods.ssksApi.fetchSsksCandidateRelationshipsPage({
      limit: 10,
      offset: 10,
      review_status: "PENDING",
      relationship_type: "PREREQUISITE_OF",
      source_skill_id: "SK-000001",
    });
    assert.equal(relPage.items.length, 10);
    assert.equal(relPage.hasNextPage, true);
    assert.equal(relPage.totalCount, 23);
    assert.match(urls[0], /^\/api\/ssks\/candidates\/relationships\?/);
    assert.match(urls[0], /limit=11/);
    assert.match(urls[0], /offset=10/);
    assert.match(urls[0], /relationship_type=PREREQUISITE_OF/);
    assert.match(urls[0], /source_skill_id=SK-000001/);

    globalThis.fetch = async (url) => {
      urls.push(String(url));
      return new Response(JSON.stringify(makeCandidateRel()), { status: 200 });
    };
    const singleRel = await mods.ssksApi.fetchSsksCandidateRelationshipById("cand-rel-1");
    assert.equal(singleRel.candidate_relationship_id, "cand-rel-1");
    assert.equal(urls[1], "/api/ssks/candidates/relationships/cand-rel-1");

    for (const status of [401, 403, 409, 422]) {
      globalThis.fetch = async () =>
        new Response(JSON.stringify({ detail: `Error ${status}` }), { status });
      await assert.rejects(
        () => mods.ssksApi.reviewCandidateRelationship("cand-rel-1", { action: "APPROVE" }),
        (err) => err instanceof mods.ssksApi.SsksApiError && err.status === status,
      );
    }
  } finally {
    globalThis.window = prevWindow;
  }
});

test("CandidateEntityReviewView renders domain labels, pending indicator, loading state, and 10-row Pagination", () => {
  const htmlPopulated = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateEntityReviewView, {
      initialPage: {
        items: [makeCandidateEntity()],
        totalCount: 14,
        hasNextPage: true,
      },
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(htmlPopulated, /<h1[^>]*font-editorial[^>]*text-\[#141413\][^>]*>Candidate <em class="text-\[#5b3df5\]">Entity Review<\/em><\/h1>/);
  assert.doesNotMatch(htmlPopulated, /<p[^>]*text-\[#5b3df5\][^>]*>Candidate Reviews<\/p>/);
  assert.doesNotMatch(htmlPopulated, /Proposed Domains/);
  assert.match(htmlPopulated, /GraphRAG/);
  assert.match(htmlPopulated, /14/);
  assert.match(htmlPopulated, /Showing 1.*of 14 candidate entities/);

  const htmlLoading = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateEntityReviewView, {
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(htmlLoading, /Loading candidate entities/);
});

test("AdminCandidatesView, CandidateRelationshipDetailDrawer, and CandidateRefineModal render SaaS UI without neo-brutalism", () => {
  const skillsMap = new Map([
    ["SK-000001", "Python"],
    ["SK-000002", "FastAPI"],
  ]);

  const listHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminCandidatesView, {
      initialPage: {
        items: [makeCandidateRel()],
        totalCount: 5,
        hasNextPage: false,
      },
      initialSkillNames: { "SK-000001": "Python", "SK-000002": "FastAPI" },
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(listHtml, /<h1[^>]*font-editorial[^>]*text-\[#141413\][^>]*>Candidate <em class="text-\[#5b3df5\]">Relationship Review<\/em><\/h1>/);
  assert.doesNotMatch(listHtml, /<p[^>]*text-\[#5b3df5\][^>]*>Candidate Reviews<\/p>/);
  assert.match(listHtml, /Python/);
  assert.match(listHtml, /FastAPI/);
  assert.match(listHtml, /Prerequisite Of/);
  assert.match(listHtml, /Confidence: 92%/);
  assert.doesNotMatch(listHtml, /Evidence &amp; Source/);
  assert.match(listHtml, />Review</);
  assert.doesNotMatch(listHtml, /Refine &amp; Verify/);
  assert.match(listHtml, /Showing 1.*of 5 candidate relationships/);

  const emptyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminCandidatesView, {
      initialPage: { items: [], totalCount: 0, hasNextPage: false },
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(emptyHtml, /No pending candidate relationships found/);

  const loadingHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminCandidatesView, {
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(loadingHtml, /Loading candidate relationships/);

  const drawerPendingHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateRelationshipDetailDrawer, {
      candidate: makeCandidateRel(),
      skillsMap,
      sources: SAMPLE_SOURCES,
      onClose: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(drawerPendingHtml, /Proposed Relationship Statement/);
  assert.match(drawerPendingHtml, /Python fundamentals appear prior to FastAPI coursework/);
  assert.match(drawerPendingHtml, /https:\/\/fastapi\.tiangolo\.com\//);
  assert.match(drawerPendingHtml, /ESCO \(European Skills Taxonomy\)/);
  assert.match(drawerPendingHtml, /Refinement &amp; Review Decision/);
  assert.match(drawerPendingHtml, /Swap Direction/);
  assert.match(drawerPendingHtml, /Approve &amp; Publish/);
  assert.match(drawerPendingHtml, />Reject</);

  const drawerResolvedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateRelationshipDetailDrawer, {
      candidate: makeCandidateRel({
        review_status: "APPROVED",
        canonical_relationship_id: "REL-000123",
        reviewed_at: "2026-12-03T09:00:00Z",
        reviewed_by: "admin-1",
        review_note: "Confirmed sequencing",
      }),
      skillsMap,
      sources: SAMPLE_SOURCES,
      onClose: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(drawerResolvedHtml, /REL-000123/);
  assert.match(drawerResolvedHtml, /Confirmed sequencing/);
  assert.doesNotMatch(drawerResolvedHtml, /Approve &amp; Publish/);

  const rejectModalHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateRefineModal, {
      isOpen: true,
      candidate: makeCandidateRel(),
      initialMode: "REJECT",
      skillsMap,
      onClose: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(rejectModalHtml, /Reject Candidate Relationship/);
  assert.match(rejectModalHtml, /Confirm Rejection/);

  // Confirm neo-brutalist CSS classes are removed across Stage 4 files
  for (const relPath of [
    "components/admin/CandidateEntityReviewView.tsx",
    "components/admin/CandidateEntityDetailPanel.tsx",
    "components/admin/CandidateEntityApproveNewForm.tsx",
    "components/admin/CandidateEntityMapExistingForm.tsx",
    "components/admin/CandidateEntityRejectForm.tsx",
    "components/admin/AdminCandidatesView.tsx",
    "components/admin/CandidateRelationshipDetailDrawer.tsx",
    "components/admin/CandidateRefineModal.tsx",
    "app/admin/candidates/entities/page.tsx",
    "app/admin/candidates/page.tsx",
  ]) {
    const code = fs.readFileSync(path.join(SRC_DIR, relPath), "utf8");
    assert.equal(code.includes("hard-shadow"), false, `${relPath} must not contain hard-shadow`);
    assert.equal(code.includes("border-ink"), false, `${relPath} must not contain border-ink`);
  }
});

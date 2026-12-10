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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage51-test-"));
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
    "components/admin/SharedKnowledgeView.tsx",
    "app/admin/knowledge/page.tsx",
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
    "app/admin/knowledge/roles/page.tsx",
    "components/admin/candidateEntityHelpers.ts",
    "components/admin/CandidateEntityApproveNewForm.tsx",
    "components/admin/CandidateEntityMapExistingForm.tsx",
    "components/admin/CandidateEntityRejectForm.tsx",
    "components/admin/CandidateEntityDetailPanel.tsx",
    "components/admin/CandidateEntityReviewView.tsx",
    "components/admin/CandidateRefineModal.tsx",
    "components/admin/CandidateRelationshipDetailDrawer.tsx",
    "components/admin/AdminCandidatesView.tsx",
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
    AdminKnowledgePage: cjsRequire("./app/admin/knowledge/page.js").default,
    SharedKnowledgeView: cjsRequire("./components/admin/SharedKnowledgeView.js").SharedKnowledgeView,
    SkillsManagementView: cjsRequire("./components/admin/knowledge/index.js").SkillsManagementView,
    RolesManagementView: cjsRequire("./components/admin/knowledge/index.js").RolesManagementView,
    RolesPage: cjsRequire("./app/admin/knowledge/roles/page.js").default,
    CandidateEntityReviewView: cjsRequire("./components/admin/CandidateEntityReviewView.js").CandidateEntityReviewView,
    CandidateEntityDetailPanel: cjsRequire("./components/admin/CandidateEntityDetailPanel.js").CandidateEntityDetailPanel,
    CandidateRefineModal: cjsRequire("./components/admin/CandidateRefineModal.js"),
    CandidateRelationshipDetailDrawer: cjsRequire("./components/admin/CandidateRelationshipDetailDrawer.js").CandidateRelationshipDetailDrawer,
    AdminCandidatesView: cjsRequire("./components/admin/AdminCandidatesView.js").AdminCandidatesView,
  };
}

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = "stage51-jwt";
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("Shared Knowledge overview renders dashboard statistics, management cards, and HTTP 500 unavailable roles fallback", async () => {
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/domains/") {
      return Response.json([{ domain_id: "DOM-IT", name: "IT", code: "IT", description: null, status: "ACTIVE" }]);
    }
    if (parsed.pathname === "/ssks/roles/") {
      return new Response("Internal Server Error", { status: 500 });
    }
    if (parsed.pathname === "/ssks/skills/") {
      return Response.json([{ skill_id: "SK-000001", preferred_name: "Python", status: "ACTIVE" }]);
    }
    if (parsed.pathname === "/ssks/relationships") {
      return Response.json([{ relationship_id: "r1", verification_status: "VERIFIED" }]);
    }
    if (parsed.pathname === "/ssks/candidates/entities") {
      return Response.json([{ candidate_entity_id: "ce-1" }, { candidate_entity_id: "ce-2" }]);
    }
    if (parsed.pathname === "/ssks/candidates/relationships") {
      return Response.json([{ candidate_relationship_id: "cr-1" }]);
    }
    return new Response("Not found", { status: 404 });
  };

  const el = await mods.AdminKnowledgePage();
  const html = ReactDOMServer.renderToStaticMarkup(el);

  assert.match(html, /Shared <em class="text-\[#5b3df5\]">Knowledge<\/em>/);
  assert.match(html, /Knowledge Base Overview/);
  assert.match(html, /Knowledge Management Modules/);
  assert.match(html, /Domains/);
  assert.match(html, /Canonical Roles/);
  assert.match(html, /Canonical Skills/);
  assert.match(html, /Verified Relationships/);
  assert.match(html, /Pending Candidate Entities/);
  assert.match(html, /Pending Candidate Relationships/);
  assert.match(html, /Unavailable/);
  assert.match(html, /Internal Server Error/);
  assert.doesNotMatch(html, /role="tablist"/);
});

test("Skills and Roles pages render Canonical Skills and Canonical Roles headings with nowrap IDs & compact truncated columns", () => {
  const skillsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.SkillsManagementView, {
      initialPage: {
        items: [
          {
            skill_id: "SK-000001",
            preferred_name: "Very Long Canonical Skill Name For Truncation Check",
            description: "Detailed skill description",
            skill_type: "PROGRAMMING_LANGUAGE",
            skill_nature: "TECHNICAL",
            status: "ACTIVE",
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
        ],
        totalCount: 1,
        hasNextPage: false,
      },
      initialDomains: [],
      initialSources: [],
    }),
  );
  assert.match(skillsHtml, /<h1[^>]*font-editorial[^>]*text-\[#141413\][^>]*>Canonical <em class="text-\[#5b3df5\]">Skills<\/em><\/h1>/);
  assert.match(skillsHtml, /whitespace-nowrap[^>]*>SK-000001/);
  assert.match(skillsHtml, /truncate font-semibold/);

  const rolesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.RolesManagementView, {
      initialPage: {
        items: [
          {
            role_id: "RL-000001",
            preferred_name: "Enterprise Solutions Architect With Long Title",
            description: "Designs platform architecture",
            domain_id: "DOM-IT",
            status: "ACTIVE",
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
        ],
        totalCount: 1,
        hasNextPage: false,
      },
      initialDomains: [{ domain_id: "DOM-IT", name: "Information Technology", code: "IT", description: null, status: "ACTIVE" }],
      initialSources: [],
    }),
  );
  assert.match(rolesHtml, /<h1[^>]*font-editorial[^>]*text-\[#141413\][^>]*>Canonical <em class="text-\[#5b3df5\]">Roles<\/em><\/h1>/);
  assert.match(rolesHtml, /whitespace-nowrap[^>]*>RL-000001/);
  assert.match(rolesHtml, /Details/);
  assert.match(rolesHtml, /Edit/);
  assert.match(rolesHtml, /Retire/);
});

test("Roles SSR surfaces upstream 500 Internal Server Error details clearly", async () => {
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/roles/") {
      return new Response("Internal Server Error", { status: 500 });
    }
    return Response.json([]);
  };

  const rolesEl = await mods.RolesPage();
  assert.match(rolesEl.props.initialError, /500/);
  assert.match(rolesEl.props.initialError, /Internal Server Error/);
});

test("CandidateEntityReviewView removes Proposed Domains table column while DetailPanel preserves domains", () => {
  const sampleCandidate = {
    candidate_entity_id: "ce-101",
    entity_type: "SKILL",
    submitted_name: "LangGraph",
    normalized_submitted_name: "langgraph",
    description: "Graph workflows",
    proposed_skill_type: "SOFTWARE_OR_TOOL",
    proposed_skill_nature: "TECHNICAL",
    proposed_domain_id: "DOM-IT",
    proposed_domain_ids: ["DOM-IT"],
    review_status: "PENDING",
    resolution_outcome: null,
    canonical_id: null,
    matched_entity_id: null,
    resolved_name: null,
    canonical_preferred_name: null,
    created_alias_id: null,
    reviewed_by: null,
    reviewed_at: null,
    review_note: null,
    source_component: "C01",
    source_reference: "job:101",
    submission_context: "Found in posting",
    observed_terms: ["LangGraph"],
    normalization_context: null,
    submission_count: 1,
    submissions: [],
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  };
  const domains = [{ domain_id: "DOM-IT", name: "Information Technology", code: "IT", description: null, status: "ACTIVE" }];

  const tableHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateEntityReviewView, {
      initialPage: { items: [sampleCandidate], totalCount: 1, hasNextPage: false },
      initialDomains: domains,
      initialSources: [],
    }),
  );
  assert.match(tableHtml, /<h1[^>]*font-editorial[^>]*text-\[#141413\][^>]*>Candidate <em class="text-\[#5b3df5\]">Entity Review<\/em><\/h1>/);
  assert.doesNotMatch(tableHtml, /<p[^>]*text-\[#5b3df5\][^>]*>Candidate Reviews<\/p>/);
  assert.doesNotMatch(tableHtml, /Proposed Domains/);
  assert.match(tableHtml, /Refresh Queue/);

  const drawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateEntityDetailPanel, {
      candidate: sampleCandidate,
      domains,
      sources: [],
      onClose: () => {},
      onResolved: () => {},
    }),
  );
  assert.match(drawerHtml, /Proposed Domains/);
  assert.match(drawerHtml, /Information Technology \(DOM-IT\)/);
});

test("CandidateRelationship review unifies inspect/refine/approve/reject in drawer and enforces rejection reason & single-line Refresh Queue", () => {
  const { validateRelationshipRejectInput, validateRelationshipApprovalInput } = mods.CandidateRefineModal;

  assert.match(String(validateRelationshipRejectInput("   ")), /rejection reason is required/i);
  assert.equal(validateRelationshipRejectInput("Duplicate link"), null);
  assert.match(
    String(
      validateRelationshipApprovalInput({
        sourceSkillId: "SK-000001",
        targetSkillId: "SK-000001",
        relationshipType: "RELATED_TO",
        evidenceUrl: "",
      }),
    ),
    /must be different/,
  );

  const tableHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminCandidatesView, {
      initialPage: {
        items: [
          {
            candidate_relationship_id: "cand-rel-1",
            source_skill_id: "SK-000001",
            target_skill_id: "SK-000002",
            proposed_relationship_type: "PART_OF",
            confidence_score: 0.88,
            review_status: "PENDING",
            source_id: null,
            review_note: null,
            evidence_description: "React forms part of MERN stack",
            evidence_url: "https://react.dev",
            reviewed_by: null,
            canonical_relationship_id: null,
            canonical_relationship: null,
            created_at: "2026-12-01T00:00:00Z",
            reviewed_at: null,
          },
        ],
        totalCount: 1,
        hasNextPage: false,
      },
      initialSkillNames: { "SK-000001": "React", "SK-000002": "MERN Stack" },
      initialSources: [],
    }),
  );

  assert.match(tableHtml, /<h1[^>]*font-editorial[^>]*text-\[#141413\][^>]*>Candidate <em class="text-\[#5b3df5\]">Relationship Review<\/em><\/h1>/);
  assert.doesNotMatch(tableHtml, /<p[^>]*text-\[#5b3df5\][^>]*>Candidate Reviews<\/p>/);
  assert.doesNotMatch(tableHtml, /Evidence &amp; Source/);
  assert.doesNotMatch(tableHtml, /React forms part of MERN stack/);
  assert.match(tableHtml, /whitespace-nowrap[^>]*>Refresh Queue/);
  assert.match(tableHtml, />Review</);

  const drawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateRelationshipDetailDrawer, {
      candidate: {
        candidate_relationship_id: "cand-rel-1",
        source_skill_id: "SK-000001",
        target_skill_id: "SK-000002",
        proposed_relationship_type: "PART_OF",
        confidence_score: 0.88,
        review_status: "PENDING",
        source_id: null,
        review_note: null,
        evidence_description: "React forms part of MERN stack",
        evidence_url: "https://react.dev",
        reviewed_by: null,
        canonical_relationship_id: null,
        canonical_relationship: null,
        created_at: "2026-12-01T00:00:00Z",
        reviewed_at: null,
      },
      skillsMap: new Map([
        ["SK-000001", "React"],
        ["SK-000002", "MERN Stack"],
      ]),
      sources: [],
      onClose: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(drawerHtml, /React forms part of MERN stack/);
  assert.match(drawerHtml, /https:\/\/react\.dev/);
  assert.match(drawerHtml, /Swap Direction/);
  assert.match(drawerHtml, /Ontology Relationship Type/);
  assert.match(drawerHtml, /Approve &amp; Publish/);
  assert.match(drawerHtml, />Reject</);
});

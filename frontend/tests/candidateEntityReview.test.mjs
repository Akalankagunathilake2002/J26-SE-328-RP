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

function compileAndLoadModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-phase4-ui-test-"));

  // Minimal CommonJS package boundary inside temp directory
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  // Lightweight next/link stub for server rendering outside Next.js runtime
  const nextStubDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextStubDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextStubDir, "link.js"),
    `const React = require("react");
     module.exports = function Link(props) {
       return React.createElement("a", { href: props.href, className: props.className }, props.children);
     };
     module.exports.default = module.exports;`,
  );

  // Lightweight re-export shims avoiding symlinks on Windows sandboxes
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

  const filesToCompile = [
    "lib/ssksProxy.ts",
    "lib/ssksApi.ts",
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
    "components/admin/candidateEntityHelpers.ts",
    "components/admin/CandidateEntityApproveNewForm.tsx",
    "components/admin/CandidateEntityMapExistingForm.tsx",
    "components/admin/CandidateEntityRejectForm.tsx",
    "components/admin/CandidateEntityAiPanel.tsx",
    "components/admin/CandidateEntityDetailPanel.tsx",
    "components/admin/CandidateEntityReviewView.tsx",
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

    // Rewrite @/* path aliases to local compiled directory
    const depth = relFile.split("/").length - 1;
    const relPrefix = depth === 0 ? "./" : "../".repeat(depth);
    const rewritten = result.outputText.replace(/require\("@\/([^"]+)"\)/g, `require("${relPrefix}$1")`);
    fs.writeFileSync(absOut, rewritten, "utf8");
  }

  const cjsRequire = createRequire(pathToFileURL(path.join(tmpBuildDir, "index.js")).href);
  mods = {
    ssksProxy: cjsRequire("./lib/ssksProxy.js"),
    ssksApi: cjsRequire("./lib/ssksApi.js"),
    helpers: cjsRequire("./components/admin/candidateEntityHelpers.js"),
    ApproveForm: cjsRequire("./components/admin/CandidateEntityApproveNewForm.js").CandidateEntityApproveNewForm,
    MapForm: cjsRequire("./components/admin/CandidateEntityMapExistingForm.js").CandidateEntityMapExistingForm,
    RejectForm: cjsRequire("./components/admin/CandidateEntityRejectForm.js").CandidateEntityRejectForm,
    DetailPanel: cjsRequire("./components/admin/CandidateEntityDetailPanel.js").CandidateEntityDetailPanel,
    ReviewView: cjsRequire("./components/admin/CandidateEntityReviewView.js").CandidateEntityReviewView,
  };
}

function makeSampleCandidate(overrides = {}) {
  return {
    candidate_entity_id: "7f3d4f8a-8f0a-4a53-b0b7-6b0b6b289c11",
    entity_type: "SKILL",
    submitted_name: "LangGraph",
    normalized_name: "langgraph",
    description: "Stateful multi-actor agent orchestration library",
    proposed_skill_type: "SOFTWARE_OR_TOOL",
    proposed_skill_nature: "TECHNICAL",
    proposed_domain_ids: ["DOM-IT"],
    source_component: "C01",
    source_reference: "topjobs:TJ-1001",
    submission_context: "Found across multiple job ads",
    normalization_context: {
      status: "SUGGESTED",
      matching_method: "FUZZY_SUGGESTION",
      suggestions: [{ canonical_id: "SK-000001", preferred_name: "Python", score: 62 }],
      retired_canonical_match: null,
    },
    review_status: "PENDING",
    resolution_outcome: null,
    canonical_id: null,
    matched_entity_id: null,
    canonical_preferred_name: null,
    resolved_name: null,
    created_alias_id: null,
    assigned_domain_ids: [],
    created_alias_ids: [],
    review_note: null,
    submission_count: 2,
    submitted_by: null,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-02T10:00:00Z",
    reviewed_at: null,
    reviewed_by: null,
    submissions: [
      {
        submission_id: "sub-1",
        source_component: "C01",
        source_reference: "topjobs:TJ-1001",
        submission_context: "Detected in AI Engineer JD",
        normalization_context: null,
        submission_method: "SERVICE",
        confidence_score: 0.88,
        model_name: null,
        evidence_reference: "job:TJ-1001",
        submitted_by: null,
        created_at: "2026-12-01T10:00:00Z",
      },
      {
        submission_id: "sub-2",
        source_component: "C02",
        source_reference: "cv:STU-19",
        submission_context: "Student project evidence",
        normalization_context: null,
        submission_method: "SERVICE",
        confidence_score: null,
        model_name: null,
        evidence_reference: null,
        submitted_by: null,
        created_at: "2026-12-02T10:00:00Z",
      },
    ],
    ...overrides,
  };
}

const SAMPLE_DOMAINS = [
  { domain_id: "DOM-IT", name: "Information Technology", code: "IT", description: null, status: "ACTIVE" },
  { domain_id: "DOM-BUS", name: "Business", code: "BUS", description: null, status: "ACTIVE" },
  { domain_id: "DOM-RET", name: "Retired Domain", code: "RET", description: null, status: "RETIRED" },
];

const SAMPLE_SOURCES = [
  {
    source_id: "aaaaaaaa-1111-4000-8000-000000000001",
    source_code: "ESCO",
    source_name: "ESCO Taxonomy",
    source_version: "1.2.1",
    last_synced_at: null,
  },
];

before(() => {
  compileAndLoadModules();
});

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

// --- 1. Proxy & Authentication Tests ---

test("proxy rejects missing session cookie with 401 and forwards admin JWT without internal service key", async () => {
  const { forwardSsksRequest } = mods.ssksProxy;
  const req = new Request("http://localhost:3000/api/ssks/candidates/entities?review_status=PENDING");
  const unauthRes = await forwardSsksRequest(req, ["candidates", "entities"], { token: null });
  assert.equal(unauthRes.status, 401);

  let capturedUrl = "";
  let capturedHeaders = {};
  const okRes = await forwardSsksRequest(
    new Request("http://localhost:3000/api/ssks/domains/?status=ACTIVE", { method: "GET" }),
    ["domains"],
    {
      token: "admin-jwt-token-xyz",
      gatewayUrl: "http://gateway.local:8080",
      fetchImpl: async (url, init) => {
        capturedUrl = String(url);
        capturedHeaders = init.headers;
        return new Response(JSON.stringify([{ domain_id: "DOM-IT" }]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      },
    },
  );
  assert.equal(okRes.status, 200);
  assert.equal(capturedUrl, "http://gateway.local:8080/ssks/domains/?status=ACTIVE");
  assert.equal(capturedHeaders.Authorization, "Bearer admin-jwt-token-xyz");
  assert.equal(capturedHeaders["X-Internal-Service-Key"], undefined);
});

test("proxy passes through 403/409/422 errors and handles gateway outage with 503", async () => {
  const { forwardSsksRequest } = mods.ssksProxy;
  for (const status of [403, 409, 422]) {
    const res = await forwardSsksRequest(
      new Request("http://localhost:3000/api/ssks/candidates/entities/123/review", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "REJECT", review_note: "bad" }),
      }),
      ["candidates", "entities", "123", "review"],
      {
        token: "jwt-1",
        fetchImpl: async () =>
          new Response(JSON.stringify({ detail: `err-${status}` }), {
            status,
            headers: { "Content-Type": "application/json" },
          }),
      },
    );
    assert.equal(res.status, status);
    assert.deepEqual(await res.json(), { detail: `err-${status}` });
  }

  const offlineRes = await forwardSsksRequest(
    new Request("http://localhost:3000/api/ssks/candidates/entities"),
    ["candidates", "entities"],
    {
      token: "jwt-1",
      fetchImpl: async () => {
        throw new Error("ECONNREFUSED");
      },
    },
  );
  assert.equal(offlineRes.status, 503);

  // Verify 307 redirect with port-stripped Location is re-anchored onto gatewayUrl
  const seenUrls = [];
  const redirectRes = await forwardSsksRequest(
    new Request("http://localhost:3000/api/ssks/skills?limit=30&status=ACTIVE&search=Py"),
    ["skills"],
    {
      token: "jwt-1",
      gatewayUrl: "http://gateway.local:8080",
      fetchImpl: async (url) => {
        seenUrls.push(String(url));
        if (seenUrls.length === 1) {
          return new Response(null, {
            status: 307,
            headers: { Location: "http://localhost/ssks/skills/?limit=30&status=ACTIVE&search=Py" },
          });
        }
        return new Response(JSON.stringify([{ skill_id: "SK-1", preferred_name: "Python" }]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      },
    },
  );
  assert.equal(redirectRes.status, 200);
  assert.deepEqual(seenUrls, [
    "http://gateway.local:8080/ssks/skills?limit=30&status=ACTIVE&search=Py",
    "http://gateway.local:8080/ssks/skills/?limit=30&status=ACTIVE&search=Py",
  ]);
});

// --- 2. ssksApi Browser Proxy Routing, Filters, Canonical Search & Errors ---

test("ssksApi routes browser requests through /api/ssks with filters, pagination, and SsksApiError", async () => {
  const prevWindow = globalThis.window;
  const prevFetch = globalThis.fetch;
  globalThis.window = {};
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return new Response(JSON.stringify([]), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  try {
    await mods.ssksApi.fetchSsksCandidateEntities({
      limit: 25,
      offset: 25,
      entity_type: "SKILL",
      review_status: "APPROVED",
      resolution_outcome: "MAPPED_EXISTING",
      source_component: "C01",
      search: "lang",
      reviewed_after: "2026-12-01T00:00:00.000Z",
    });

    assert.equal(calls.length, 1);
    assert.match(calls[0].url, /^\/api\/ssks\/candidates\/entities\?/);
    assert.match(calls[0].url, /entity_type=SKILL/);
    assert.match(calls[0].url, /review_status=APPROVED/);
    assert.match(calls[0].url, /resolution_outcome=MAPPED_EXISTING/);
    assert.match(calls[0].url, /source_component=C01/);
    assert.match(calls[0].url, /search=lang/);
    assert.match(calls[0].url, /offset=25/);

    // Verify canonical search uses bounded search endpoint (not full catalogue dump) without trailing-slash redirects.
    await mods.ssksApi.fetchSsksSkills({ status: "ACTIVE", search: "Py", limit: 30, offset: 0 });
    assert.equal(calls[1].url, "/api/ssks/skills?limit=30&offset=0&status=ACTIVE&search=Py");
    await mods.ssksApi.fetchSsksRoles({ status: "ACTIVE", search: "Eng", limit: 30, offset: 0 });
    assert.equal(calls[2].url, "/api/ssks/roles?limit=30&offset=0&status=ACTIVE&search=Eng");
    await mods.ssksApi.fetchSsksDomains({ status: "ACTIVE" });
    assert.equal(calls[3].url, "/api/ssks/domains?status=ACTIVE");

    // Verify 401/403/409/422 error parsing via formatSsksReviewError
    for (const [status, detail, relogin, forbidden, conflict, validation] of [
      [401, "Session expired", true, false, false, false],
      [403, "Admin authorization required", false, true, false, false],
      [409, "Candidate has already been reviewed", false, false, true, false],
      [422, "review_note is required", false, false, false, true],
    ]) {
      globalThis.fetch = async () =>
        new Response(JSON.stringify({ detail, error_code: `ERR_${status}` }), {
          status,
          headers: { "Content-Type": "application/json" },
        });
      await assert.rejects(
        () => mods.ssksApi.reviewCandidateEntity("cand-1", { action: "REJECT", review_note: "x" }),
        (err) => {
          assert.equal(err instanceof mods.ssksApi.SsksApiError, true);
          const formatted = mods.helpers.formatSsksReviewError(err);
          assert.equal(formatted.requiresRelogin, relogin);
          assert.equal(formatted.isForbidden, forbidden);
          assert.equal(formatted.isConflict, conflict);
          assert.equal(formatted.isValidation, validation);
          assert.match(formatted.message, new RegExp(detail));
          return true;
        },
      );
    }

    // Verify network failure formatting
    globalThis.fetch = async () => {
      throw new Error("socket hang up");
    };
    await assert.rejects(
      () => mods.ssksApi.fetchSsksCandidateEntityById("cand-1"),
      (err) => {
        const formatted = mods.helpers.formatSsksReviewError(err);
        assert.equal(formatted.title, "Network Connection Error");
        return true;
      },
    );
  } finally {
    globalThis.window = prevWindow;
    globalThis.fetch = prevFetch;
  }
});

// --- 3. Form Validation & Payload Construction (APPROVE_NEW / MAP_EXISTING / REJECT) ---

test("APPROVE_NEW validation and payload respect SKILL/ROLE distinction and explicit alias opt-in", () => {
  const { validateApproveNewForm, buildApproveNewPayload } = mods.helpers;

  // Missing skillType for SKILL rejected
  assert.match(
    validateApproveNewForm({
      entityType: "SKILL",
      submittedName: "LangGraph",
      preferredName: "LangGraph",
      description: "",
      skillType: "",
      skillNature: "",
      domainIds: [],
      addSubmittedNameAsAlias: false,
      aliases: [],
      externalIds: [],
      reviewNote: "",
    }),
    /Skill type is required/,
  );

  // ROLE succeeds without skillType and strips skill fields from payload
  const roleInput = {
    entityType: "ROLE",
    submittedName: "AI Architect",
    preferredName: "AI Platform Architect",
    description: "Enterprise AI architecture",
    skillType: "IGNORED",
    skillNature: "IGNORED",
    domainIds: ["DOM-IT"],
    addSubmittedNameAsAlias: false,
    aliases: [{ alias_text: "AI Systems Architect", verification_status: "VERIFIED" }],
    externalIds: [],
    reviewNote: "Approved role",
  };
  assert.equal(validateApproveNewForm(roleInput), null);
  const rolePayload = buildApproveNewPayload(roleInput);
  assert.equal(rolePayload.action, "APPROVE_NEW");
  assert.equal(rolePayload.add_submitted_name_as_alias, false);
  assert.equal("skill_type" in rolePayload, false);
  assert.equal("skill_nature" in rolePayload, false);
  assert.deepEqual(rolePayload.aliases, [
    { alias_text: "AI Systems Architect", verification_status: "VERIFIED", source_id: null },
  ]);

  // SKILL payload keeps skillType/skillNature and opt-in submitted alias
  const skillInput = {
    entityType: "SKILL",
    submittedName: "TF",
    preferredName: "TensorFlow",
    description: "ML framework",
    skillType: "SOFTWARE_OR_TOOL",
    skillNature: "TECHNICAL",
    domainIds: ["DOM-IT", "DOM-IT"],
    addSubmittedNameAsAlias: true,
    aliases: [],
    externalIds: [
      { source_id: SAMPLE_SOURCES[0].source_id, external_identifier: "esco:tf" },
    ],
    reviewNote: "Approved",
  };
  assert.equal(validateApproveNewForm(skillInput), null);
  const skillPayload = buildApproveNewPayload(skillInput);
  assert.equal(skillPayload.skill_type, "SOFTWARE_OR_TOOL");
  assert.equal(skillPayload.add_submitted_name_as_alias, true);
  assert.deepEqual(skillPayload.domain_ids, ["DOM-IT"]);
});

test("MAP_EXISTING validation rejects inactive/cross-type targets and defaults create_alias to false", () => {
  const { validateMapExistingForm, buildMapExistingPayload } = mods.helpers;

  // Reject cross-type SKILL -> ROLE
  assert.match(
    validateMapExistingForm({
      candidateEntityType: "SKILL",
      target: {
        kind: "ROLE",
        item: { role_id: "RL-000001", preferred_name: "Backend Engineer", status: "ACTIVE" },
      },
      createAlias: false,
      aliasName: "",
      aliasVerificationStatus: "VERIFIED",
      domainIds: [],
      reviewNote: "",
    }),
    /Cross-type mapping/,
  );

  // Reject inactive RETIRED target
  assert.match(
    validateMapExistingForm({
      candidateEntityType: "SKILL",
      target: {
        kind: "SKILL",
        item: { skill_id: "SK-000099", preferred_name: "Cobol", status: "RETIRED" },
      },
      createAlias: false,
      aliasName: "",
      aliasVerificationStatus: "VERIFIED",
      domainIds: [],
      reviewNote: "",
    }),
    /Only ACTIVE canonical entities/,
  );

  // Require alias name when createAlias=true
  const activeSkillTarget = {
    kind: "SKILL",
    item: { skill_id: "SK-000001", preferred_name: "Python", status: "ACTIVE" },
  };
  assert.match(
    validateMapExistingForm({
      candidateEntityType: "SKILL",
      target: activeSkillTarget,
      createAlias: true,
      aliasName: "   ",
      aliasVerificationStatus: "VERIFIED",
      domainIds: [],
      reviewNote: "",
    }),
    /Enter an explicit synonym/,
  );

  // Mapping without alias omits alias_name completely
  const noAliasPayload = buildMapExistingPayload({
    candidateEntityType: "SKILL",
    target: activeSkillTarget,
    createAlias: false,
    aliasName: "Python Scripting",
    aliasVerificationStatus: "VERIFIED",
    domainIds: ["DOM-BUS"],
    reviewNote: "Related concept mapped without synonym",
  });
  assert.equal(noAliasPayload.action, "MAP_EXISTING");
  assert.equal(noAliasPayload.target_entity_id, "SK-000001");
  assert.equal(noAliasPayload.create_alias, false);
  assert.equal("alias_name" in noAliasPayload, false);

  // Explicit alias creation includes alias_name
  const withAliasPayload = buildMapExistingPayload({
    candidateEntityType: "SKILL",
    target: activeSkillTarget,
    createAlias: true,
    aliasName: "Python 3",
    aliasVerificationStatus: "VERIFIED",
    domainIds: [],
    reviewNote: "Synonym confirmed",
  });
  assert.equal(withAliasPayload.create_alias, true);
  assert.equal(withAliasPayload.alias_name, "Python 3");
  assert.equal(withAliasPayload.alias_verification_status, "VERIFIED");
});

test("REJECT requires a non-empty rejection reason and constructs exact payload", () => {
  const { validateRejectForm, buildRejectPayload } = mods.helpers;
  assert.match(validateRejectForm("   "), /rejection reason is required/i);
  assert.equal(validateRejectForm("Not a real skill"), null);
  assert.deepEqual(buildRejectPayload("  Noise token  "), {
    action: "REJECT",
    review_note: "Noise token",
  });
});

// --- 4. React Component Rendering Verification ---

test("CandidateEntityReviewView renders queue table rows, empty state, and Pending/Approved/Rejected sections", () => {
  const htmlPopulated = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReviewView, {
      initialCandidates: [makeSampleCandidate()],
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(htmlPopulated, /Candidate <em class="text-\[#5b3df5\]">Entity Review<\/em>/);
  assert.match(htmlPopulated, /Pending/);
  assert.match(htmlPopulated, /Approved/);
  assert.match(htmlPopulated, /Rejected/);
  assert.match(htmlPopulated, /LangGraph/);
  assert.match(htmlPopulated, /topjobs:TJ-1001/);

  const htmlEmpty = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReviewView, {
      initialCandidates: [],
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(htmlEmpty, /No pending candidate entities found/);
});

test("CandidateEntityDetailPanel shows provenance, informational hints, and hides review actions when resolved", () => {
  const pendingHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.DetailPanel, {
      candidate: makeSampleCandidate(),
      domains: SAMPLE_DOMAINS,
      sources: SAMPLE_SOURCES,
      onClose: () => {},
      onResolved: () => {},
    }),
  );
  assert.match(pendingHtml, /Normalization Context \(Informational Only\)/);
  assert.match(pendingHtml, /Submission Provenance \(2\)/);
  assert.match(pendingHtml, /cv:STU-19/);
  assert.match(pendingHtml, /Approve as New Canonical Entity/);
  assert.match(pendingHtml, /Map to Existing Canonical Entity/);
  assert.match(pendingHtml, /Reject Candidate/);

  const approvedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.DetailPanel, {
      candidate: makeSampleCandidate({
        review_status: "APPROVED",
        resolution_outcome: "MAPPED_EXISTING",
        canonical_id: "SK-000001",
        matched_entity_id: "SK-000001",
        resolved_name: "Python",
        canonical_preferred_name: "Python",
        reviewed_by: "11111111-1111-1111-1111-111111111111",
        reviewed_at: "2026-12-02T11:00:00Z",
        review_note: "Mapped to Python",
      }),
      domains: SAMPLE_DOMAINS,
      sources: SAMPLE_SOURCES,
      onClose: () => {},
      onResolved: () => {},
    }),
  );
  assert.match(approvedHtml, /Resolution Audit Summary/);
  assert.match(approvedHtml, /Mapped to Existing/);
  assert.match(approvedHtml, /SK-000001/);
  assert.doesNotMatch(approvedHtml, /Administrator Resolution Action/);

  const rejectedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.DetailPanel, {
      candidate: makeSampleCandidate({
        review_status: "REJECTED",
        resolution_outcome: "REJECTED",
        review_note: "Workplace trait, not a technical skill",
        reviewed_by: "11111111-1111-1111-1111-111111111111",
        reviewed_at: "2026-12-02T11:30:00Z",
      }),
      domains: SAMPLE_DOMAINS,
      sources: SAMPLE_SOURCES,
      onClose: () => {},
      onResolved: () => {},
    }),
  );
  assert.match(rejectedHtml, /Rejection Reason/);
  assert.match(rejectedHtml, /Workplace trait, not a technical skill/);
  assert.doesNotMatch(rejectedHtml, /Administrator Resolution Action/);
});

test("Review forms render entity-appropriate fields (SKILL vs ROLE) and explicit alias guidance", () => {
  const skillApproveHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ApproveForm, {
      candidate: makeSampleCandidate({ entity_type: "SKILL" }),
      domains: SAMPLE_DOMAINS,
      sources: SAMPLE_SOURCES,
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(skillApproveHtml, /Skill Type/);
  assert.match(skillApproveHtml, /Skill Nature/);
  assert.match(skillApproveHtml, /DOM-IT/);
  assert.doesNotMatch(skillApproveHtml, /DOM-RET/);

  const roleApproveHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ApproveForm, {
      candidate: makeSampleCandidate({
        entity_type: "ROLE",
        submitted_name: "Platform Engineer",
        proposed_skill_type: null,
        proposed_skill_nature: null,
      }),
      domains: SAMPLE_DOMAINS,
      sources: SAMPLE_SOURCES,
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.doesNotMatch(roleApproveHtml, /Skill Type/);
  assert.doesNotMatch(roleApproveHtml, /Skill Nature/);
  assert.match(roleApproveHtml, /Canonical Domain/);
  assert.match(roleApproveHtml, /No domain \(unassigned\)/);

  // ROLE rejects multiple domains in validation
  const badRoleErr = mods.helpers.validateApproveNewForm({
    entityType: "ROLE",
    submittedName: "Platform Engineer",
    preferredName: "Platform Engineer",
    description: "",
    skillType: "",
    skillNature: "",
    domainIds: ["DOM-IT", "DOM-BUS"],
    addSubmittedNameAsAlias: false,
    aliases: [],
    externalIds: [],
    reviewNote: "",
  });
  assert.match(String(badRoleErr), /at most one domain/i);

  const mapHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.MapForm, {
      candidate: makeSampleCandidate(),
      domains: SAMPLE_DOMAINS,
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(mapHtml, /Searching canonical entities\.\.\./);
  assert.doesNotMatch(mapHtml, /No active canonical skills matched/);
  assert.match(mapHtml, /Create submitted name as a verified alias/);
  assert.doesNotMatch(mapHtml, /Explicit Alias Name/);

  const rejectHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.RejectForm, {
      candidate: makeSampleCandidate(),
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(rejectHtml, /Rejection Reason/);
  assert.match(rejectHtml, /submission provenance remain preserved/);
});

test("ReviewView error states format 500/503 cleanly and suppress false empty-state message", () => {
  const { SsksApiError } = mods.ssksApi;
  const { formatSsksReviewError } = mods.helpers;

  const formatted500 = formatSsksReviewError(
    new SsksApiError("Internal Server Error (HTTP 500)", {
      status: 500,
      detail: "Internal Server Error",
    }),
  );
  assert.equal(formatted500.title, "Server Error (HTTP 500)");
  assert.match(formatted500.message, /SSKS encountered a backend error/);

  const formatted503 = formatSsksReviewError(
    new SsksApiError("Service Unavailable (HTTP 503)", {
      status: 503,
      detail: "SSKS service temporarily unavailable",
    }),
  );
  assert.equal(formatted503.title, "Service Unavailable (HTTP 503)");
  assert.equal(formatted503.message, "SSKS service temporarily unavailable");

  const errorViewHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReviewView, {
      initialCandidates: undefined,
      initialError: "SSKS SSR request failed (500) for /ssks/candidates/entities?review_status=PENDING",
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.match(errorViewHtml, /Failed to Load Candidate Entities/);
  assert.match(errorViewHtml, /SSKS SSR request failed \(500\)/);
  assert.match(errorViewHtml, /Try again/);
  assert.doesNotMatch(errorViewHtml, /No pending candidate entities found/);
});

test("formatSsksReviewError renders actionable conflict guidance for structured 409 responses", () => {
  const { SsksApiError } = mods.ssksApi;
  const { formatSsksReviewError } = mods.helpers;

  const retiredAliasConflict = formatSsksReviewError(
    new SsksApiError("Conflict", {
      status: 409,
      detail: "A verified role alias already exists for 'Retired Alias' on role 'Old Role' (RL-000090) [RETIRED]",
      errorCode: "VERIFIED_ALIAS_EXISTS",
      payload: {
        error_code: "VERIFIED_ALIAS_EXISTS",
        conflicting_field: "aliases",
        canonical_id: "RL-000090",
        entity_status: "RETIRED",
      },
    }),
  );
  assert.equal(retiredAliasConflict.title, "Conflict Detected");
  assert.equal(retiredAliasConflict.isConflict, true);
  assert.match(retiredAliasConflict.message, /RL-000090/);
  assert.match(retiredAliasConflict.guidance || "", /retired entity/i);

  const extConflict = formatSsksReviewError(
    new SsksApiError("Conflict", {
      status: 409,
      detail: "External identifier 'esco:role:1' for source 'SRC-ESCO' is already assigned to role 'Backend' (RL-000001).",
      errorCode: "EXTERNAL_ID_ALREADY_ASSIGNED",
      payload: {
        error_code: "EXTERNAL_ID_ALREADY_ASSIGNED",
        conflicting_field: "external_ids",
      },
    }),
  );
  assert.equal(extConflict.isConflict, true);
  assert.match(extConflict.guidance || "", /external identifier is not already assigned/i);

  const approveWithConflictHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ApproveForm, {
      candidate: makeSampleCandidate({ entity_type: "ROLE", submitted_name: "AI Platform Lead" }),
      domains: SAMPLE_DOMAINS,
      sources: SAMPLE_SOURCES,
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(approveWithConflictHtml, /Review &amp; Approve New/);
});

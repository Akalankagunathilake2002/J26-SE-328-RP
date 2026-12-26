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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-pdf-chart-test-"));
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

  fs.mkdirSync(path.join(tmpBuildDir, "node_modules/next"), { recursive: true });
  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules/next/headers.js"),
    `module.exports = {
      async cookies() {
        return { get(name) { return name === "skillaro_session" && globalThis.__TEST_SESSION_TOKEN__ ? { value: globalThis.__TEST_SESSION_TOKEN__ } : undefined; } };
      },
    };`,
  );
  // Stub Next.js router hooks and Server Actions used by CareerReadinessResultModal
  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules/next/navigation.js"),
    `module.exports = {
      useRouter() {
        return { push() {}, replace() {}, prefetch() {}, back() {}, forward() {}, refresh() {} };
      },
      usePathname() { return "/skill-analysis"; },
      useSearchParams() { return new URLSearchParams(); },
    };`,
  );
  fs.writeFileSync(
    path.join(tmpBuildDir, "lib_auth_stub.js"),
    `module.exports = {
      SESSION_COOKIE: "skillaro_session",
      async getCurrentUser() { return globalThis.__TEST_SESSION_USER__ ?? null; },
    };`,
  );
  fs.writeFileSync(
    path.join(tmpBuildDir, "actions_improvement_plans_stub.js"),
    `module.exports = {
      async improvementPlanFor() { return null; },
      async startImprovementPlan() { return {}; },
    };`,
  );

  const filesToCompile = [
    "lib/studentProxy.ts",
    "lib/profileApi.ts",
    "lib/readinessApi.ts",
    "lib/improvementPlanSelection.ts",
    "lib/assessmentPresentation.ts",
    "lib/reportGenerator.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/ProgressAndMatches.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
    "app/api/readiness/student/analyses/[analysisId]/report/pdf/route.ts",
  ];

  for (const relFile of filesToCompile) {
    const absInput = path.join(SRC_DIR, relFile);
    let sourceText = fs.readFileSync(absInput, "utf8");
    sourceText = sourceText.replace(/from\s+["']@\/([^"']+)["']/g, (_, subPath) => {
      if (subPath === "lib/auth") {
        const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
        let rel = path.relative(fromDir, path.join(tmpBuildDir, "lib_auth_stub")).replace(/\\/g, "/");
        if (!rel.startsWith(".")) rel = `./${rel}`;
        return `from "${rel}"`;
      }
      if (subPath === "app/actions/improvementPlans") {
        const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
        let rel = path.relative(fromDir, path.join(tmpBuildDir, "actions_improvement_plans_stub")).replace(/\\/g, "/");
        if (!rel.startsWith(".")) rel = `./${rel}`;
        return `from "${rel}"`;
      }
      const targetAbs = path.join(tmpBuildDir, subPath);
      const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
      let rel = path.relative(fromDir, targetAbs).replace(/\\/g, "/");
      if (!rel.startsWith(".")) rel = `./${rel}`;
      return `from "${rel}"`;
    });

    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
        jsx: ts.JsxEmit.ReactJSX,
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
    pdfRoute: cjsRequire("./app/api/readiness/student/analyses/[analysisId]/report/pdf/route.js"),
    reportGen: cjsRequire("./lib/reportGenerator.js"),
    readinessApi: cjsRequire("./lib/readinessApi.js"),
    progress: cjsRequire("./components/skill-analysis/ProgressAndMatches.js"),
    modal: cjsRequire("./components/skill-analysis/CareerReadinessResultModal.js"),
  };
}

before(() => {
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  delete globalThis.__TEST_SESSION_USER__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("1. Student PDF proxy route enforces auth, validates disposition, and forwards binary PDF + Content-Disposition", async () => {
  const { GET } = mods.pdfRoute;

  // Unauthenticated request returns 401
  delete globalThis.__TEST_SESSION_TOKEN__;
  delete globalThis.__TEST_SESSION_USER__;
  const unauthRes = await GET(
    new Request("http://localhost/api/readiness/student/analyses/ana-1/report/pdf?disposition=inline"),
    { params: Promise.resolve({ analysisId: "ana-1" }) },
  );
  assert.equal(unauthRes.status, 401);

  // Authenticated inline request forwards Bearer token and preserves Content-Disposition + PDF bytes
  globalThis.__TEST_SESSION_TOKEN__ = "jwt-pdf-secret";
  globalThis.__TEST_SESSION_USER__ = { id: "stu-1", role: "user", full_name: "Salma Perera" };

  // Reject invalid disposition cleanly
  const badRes = await GET(
    new Request("http://localhost/api/readiness/student/analyses/ana-1/report/pdf?disposition=evil"),
    { params: Promise.resolve({ analysisId: "ana-1" }) },
  );
  assert.equal(badRes.status, 400);

  let seenUrl = "";
  let seenAuth = "";
  globalThis.fetch = async (url, init) => {
    seenUrl = String(url);
    seenAuth = init?.headers?.Authorization || "";
    return new Response(new TextEncoder().encode("%PDF-1.4\n%%EOF\n"), {
      status: 200,
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": 'attachment; filename="Skillaro_Report_ana.pdf"',
      },
    });
  };

  const okRes = await GET(
    new Request("http://localhost/api/readiness/student/analyses/ana-1/report/pdf?disposition=attachment"),
    { params: Promise.resolve({ analysisId: "ana-1" }) },
  );
  assert.equal(okRes.status, 200);
  assert.equal(seenAuth, "Bearer jwt-pdf-secret");
  assert.match(seenUrl, /\/readiness\/analyses\/ana-1\/report\/pdf\?disposition=attachment&student_name=Salma\+Perera/);
  assert.equal(okRes.headers.get("content-type"), "application/pdf");
  assert.equal(
    okRes.headers.get("content-disposition"),
    'attachment; filename="Skillaro_Report_ana.pdf"',
  );
  const bodyBytes = Buffer.from(await okRes.arrayBuffer());
  assert.equal(bodyBytes.toString("ascii").startsWith("%PDF-1.4"), true);

  // Authenticated inline request forwards inline Content-Disposition
  globalThis.fetch = async (url, init) => {
    seenUrl = String(url);
    seenAuth = init?.headers?.Authorization || "";
    return new Response(new TextEncoder().encode("%PDF-1.4\n%%EOF\n"), {
      status: 200,
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": 'inline; filename="Skillaro_Report_ana.pdf"',
      },
    });
  };
  const inlineRes = await GET(
    new Request("http://localhost/api/readiness/student/analyses/ana-1/report/pdf?disposition=inline"),
    { params: Promise.resolve({ analysisId: "ana-1" }) },
  );
  assert.equal(inlineRes.status, 200);
  assert.match(seenUrl, /\?disposition=inline&student_name=Salma\+Perera/);
  assert.equal(inlineRes.headers.get("content-type"), "application/pdf");
  assert.equal(
    inlineRes.headers.get("content-disposition"),
    'inline; filename="Skillaro_Report_ana.pdf"',
  );

  // Proxy transparently preserves upstream 403/404/500 error statuses rather than masquerading as 200
  for (const upstreamStatus of [403, 404, 500]) {
    globalThis.fetch = async () =>
      Response.json({ detail: `Upstream ${upstreamStatus}` }, { status: upstreamStatus });
    const errRes = await GET(
      new Request("http://localhost/api/readiness/student/analyses/ana-1/report/pdf?disposition=inline"),
      { params: Promise.resolve({ analysisId: "ana-1" }) },
    );
    assert.equal(errRes.status, upstreamStatus);
  }
});

test("2. View Report opens inline PDF in new tab and cleans up blank preview tab on error; Download PDF rejects non-PDF responses", async () => {
  const { viewCareerReadinessReport, downloadCareerReadinessReport } = mods.reportGen;
  const prevWindow = globalThis.window;
  const prevCreateObjectURL = globalThis.URL.createObjectURL;

  try {
    let tabClosed = false;
    globalThis.window = {
      open() {
        return {
          location: { href: "" },
          close() {
            tabClosed = true;
          },
        };
      },
    };
    globalThis.fetch = async () =>
      new Response("<html>Unexpected HTML error page</html>", {
        status: 200,
        headers: { "Content-Type": "text/html" },
      });

    await assert.rejects(
      () => viewCareerReadinessReport("ana-html-err", "SWE"),
      /Expected a PDF document/,
    );
    assert.equal(tabClosed, true);

    await assert.rejects(
      () => downloadCareerReadinessReport("ana-html-err", "SWE"),
      /Expected a PDF document/,
    );

    // HTTP 404/401/403/500 error responses throw structured ReadinessApiError instead of treating as PDF
    const { ReadinessApiError } = mods.readinessApi;
    globalThis.fetch = async () =>
      new Response("<html>404</html>", { status: 404, headers: { "Content-Type": "text/html" } });
    await assert.rejects(
      () => downloadCareerReadinessReport("ana-missing-proxy", "SWE"),
      (err) => err instanceof ReadinessApiError && err.errorCode === "PROXY_ROUTE_NOT_FOUND",
    );

    globalThis.fetch = async () => Response.json({ detail: "Not Found" }, { status: 404 });
    await assert.rejects(
      () => downloadCareerReadinessReport("ana-missing-backend", "SWE"),
      (err) => err instanceof ReadinessApiError && err.errorCode === "BACKEND_ROUTE_NOT_FOUND",
    );

    globalThis.fetch = async () => Response.json({ detail: "Forbidden" }, { status: 403 });
    await assert.rejects(
      () => downloadCareerReadinessReport("ana-forbidden", "SWE"),
      (err) => err instanceof ReadinessApiError && err.errorCode === "FORBIDDEN",
    );

    globalThis.fetch = async () => Response.json({ detail: "Unauthorized" }, { status: 401 });
    await assert.rejects(
      () => downloadCareerReadinessReport("ana-unauth", "SWE"),
      (err) => err instanceof ReadinessApiError && err.errorCode === "UNAUTHORIZED",
    );

    globalThis.fetch = async () => Response.json({ detail: "PDF failure" }, { status: 500 });
    await assert.rejects(
      () => downloadCareerReadinessReport("ana-500", "SWE"),
      (err) => err instanceof ReadinessApiError && err.statusCode === 500,
    );
  } finally {
    globalThis.window = prevWindow;
    globalThis.URL.createObjectURL = prevCreateObjectURL;
  }
});

test("3. ProgressAndMatches left-aligns bars with compact fixed widths instead of stretching few bars across the full card", () => {
  const { ProgressAndMatches } = mods.progress;
  const items = [
    {
      analysis_id: "a1",
      role_id: "RL-SWE",
      role_name: "Software Engineer",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      scoring_config_version: "v1.2",
      status: "COMPLETED",
      readiness_percentage: 58,
      completed_at: "2026-12-01T10:00:00Z",
    },
    {
      analysis_id: "a2",
      role_id: "RL-SWE",
      role_name: "Software Engineer",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      scoring_config_version: "v1.2",
      status: "COMPLETED",
      readiness_percentage: 74,
      completed_at: "2026-12-10T10:00:00Z",
    },
  ];

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ProgressAndMatches, {
      items,
      loading: false,
    }),
  );

  // Uses left-aligned compact flex row with horizontal scroll fallback rather than stretching grid columns
  assert.match(html, /overflow-x-auto/);
  assert.match(html, /flex h-36 w-max min-w-0 items-end justify-start gap-3/);
  assert.match(html, /w-14 shrink-0/);
  assert.match(html, /w-9 rounded-t-xl/);
  assert.doesNotMatch(html, /gridTemplateColumns|grid-template-columns/);

  // Preserves percentages above bars and chronological dates below bars
  assert.match(html, /58%.*74%/);
  assert.match(html, /Dec 1.*Dec 10/);
});

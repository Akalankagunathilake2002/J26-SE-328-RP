import { Navbar } from "@/components/home/Navbar";
import { SkillAnalysisDashboard } from "@/components/skill-analysis/SkillAnalysisDashboard";
import { requireUser } from "@/lib/auth";

export const metadata = {
  title: "Career Readiness Analysis | Skillaro",
  description:
    "Evaluate your skills, education, and practical experience against target industry roles.",
};

export default async function SkillAnalysisPage() {
  const user = await requireUser("/skill-analysis");
  const firstName = user.full_name.trim().split(/\s+/)[0] || "Student";
  const studentName = user.full_name.trim() || undefined;

  return (
    <div className="min-h-screen bg-[#f4f2ee] text-[#141413]">
      <Navbar currentPath="/skill-analysis" />

      <main className="mx-auto max-w-[1180px] px-4 py-7 sm:px-6 sm:py-9">
        <SkillAnalysisDashboard
          userId={user.id}
          firstName={firstName}
          studentName={studentName}
        />
      </main>
    </div>
  );
}

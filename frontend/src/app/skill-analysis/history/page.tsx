import { Navbar } from "@/components/home/Navbar";
import { HeroSection } from "@/components/skill-analysis/HeroSection";
import { RecentAnalysisHistory } from "@/components/skill-analysis/RecentAnalysisHistory";
import { requireUser } from "@/lib/auth";

export const metadata = {
  title: "Analysis History | Skillaro",
  description:
    "Review your saved career readiness analyses, reopen immutable results, and download reports.",
};

export default async function SkillAnalysisHistoryPage() {
  const user = await requireUser("/skill-analysis/history");
  const firstName = user.full_name.trim().split(/\s+/)[0] || "Student";
  const studentName = user.full_name.trim() || undefined;

  return (
    <div className="min-h-screen bg-page text-[#141413]">
      <Navbar currentPath="/skill-analysis" />

      <main className="mx-auto flex max-w-[980px] flex-col gap-6 px-4 py-8 sm:px-6 sm:py-10">
        <HeroSection
          firstName={firstName}
          activeTab="history"
          title="Analysis History"
          subtitle="Reopen any completed role or vacancy readiness snapshot or download its saved PDF report."
        />

        <RecentAnalysisHistory userId={user.id} studentName={studentName} />
      </main>
    </div>
  );
}

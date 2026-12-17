import { StudentAnalysisSubNav } from "@/components/student/ui";

interface HeroSectionProps {
  firstName?: string;
  activeTab?: "analysis" | "history";
  title?: string;
  subtitle?: string;
}

export function HeroSection({
  firstName,
  activeTab = "analysis",
  title,
  subtitle,
}: HeroSectionProps = {}) {
  const resolvedSubtitle =
    subtitle ||
    (firstName
      ? `${firstName}, compare your verified skills, education, and experience against real industry benchmarks.`
      : "Compare your verified skills, education, and experience against real industry benchmarks.");

  return (
    <header className="flex flex-col gap-4 border-b border-[#e6e2da] pb-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="max-w-2xl">
        <p className="text-[12.5px] font-extrabold uppercase tracking-[0.12em] text-[#5b3df5]">
          Skill Analysis
        </p>
        <h1 className="mt-1 font-editorial text-[32px] font-semibold leading-[1.08] tracking-[-0.015em] text-[#141413] sm:text-[38px]">
          {title ? (
            title
          ) : activeTab === "history" ? (
            <>
              Analysis <em className="text-[#5b3df5]">History</em>
            </>
          ) : (
            <>
              Career Readiness <em className="text-[#5b3df5]">Analysis</em>
            </>
          )}
        </h1>
        <p className="mt-1.5 text-[15px] leading-relaxed text-[#5c5a55]">
          {resolvedSubtitle}
        </p>
      </div>

      <div className="shrink-0">
        <StudentAnalysisSubNav activeTab={activeTab} />
      </div>
    </header>
  );
}

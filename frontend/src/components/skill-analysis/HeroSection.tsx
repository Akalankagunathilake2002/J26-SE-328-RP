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
  title = "Career Readiness Analysis",
  subtitle,
}: HeroSectionProps = {}) {
  const resolvedSubtitle =
    subtitle ||
    (firstName
      ? `${firstName}, compare your verified skills, education, and experience against real industry benchmarks.`
      : "Compare your verified skills, education, and experience against real industry benchmarks.");

  return (
    <header className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
      <div className="max-w-2xl">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#5b3df5]">
          Student Readiness Workspace
        </p>
        <h1 className="mt-1.5 font-display text-3xl font-semibold tracking-tight text-[#141413] sm:text-4xl">
          {title}
        </h1>
        <p className="mt-2 text-sm leading-relaxed text-[#5f5f5f] sm:text-base">
          {resolvedSubtitle}
        </p>
      </div>

      <div className="shrink-0">
        <StudentAnalysisSubNav activeTab={activeTab} />
      </div>
    </header>
  );
}

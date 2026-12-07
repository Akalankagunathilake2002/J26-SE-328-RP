import { JobForm } from "@/components/company/JobForm";
import { getMyCompanyCached } from "@/lib/companyPortal";
import { getJobFormOptions } from "@/lib/jobs";

export default async function PostJobPage() {
  const result = await getMyCompanyCached();
  if (result.status !== "ok" || !result.company) return null;
  const options = await getJobFormOptions();

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-display text-[34px] leading-tight font-semibold sm:text-[36px]">
          Post a <em className="text-[#5b3df5]">job</em>
        </h1>
        <p className="mt-1 text-[15px] text-[#5a5663]">
          Pick the role first. Skillaro shows what other employers ask for in this role, so you start from a ready list.
        </p>
      </div>
      <JobForm options={options} companyVerified={result.company.status === "VERIFIED"} />
    </div>
  );
}

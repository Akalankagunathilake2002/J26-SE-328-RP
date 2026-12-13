import { ArrowLeft, Video } from "lucide-react";
import Link from "next/link";

import { LiveInterview } from "@/components/company/LiveInterview";
import { Pill } from "@/components/jobs/ui";
import InterviewReport from "@/components/mock-interview/InterviewReport";
import { getInvitation, INVITATION_STATUS, interviewTime, invitationReport, type Invitation } from "@/lib/invitations";
import type { InterviewReport as Report } from "@/lib/ragApi";

export const metadata = { title: "Interview report — Skillaro" };

/** An AI interview this company scheduled: watch it live, then its recording and report (company portal) */
export default async function CompanyInterviewReportPage({ params }: PageProps<"/company/interviews/[id]">) {
  const { id } = await params;
  let data: { invitation: Invitation; report: Report | null; answers_being_scored: number } | null = null;
  let error: string | null = null;
  try {
    const invitation = await getInvitation(id);
    // No report until the candidate starts; the page then offers the live view
    data = invitation.session_id ? await invitationReport(id) : { invitation, report: null, answers_being_scored: 0 };
  } catch (e) {
    error = e instanceof Error ? e.message : "The report can't be loaded right now.";
  }

  return (
    <div className="flex flex-col gap-4 text-[#1d1b24]">
      <Link
        href={data ? `/company/applicants?id=${data.invitation.application_id}` : "/company/applicants"}
        className="inline-flex items-center gap-1.5 self-start text-sm font-bold text-[#4a2fd0] underline-offset-2 hover:underline"
      >
        <ArrowLeft className="size-4" aria-hidden="true" /> Back to applicants
      </Link>
      {error || !data ? (
        <p className="rounded-[18px] border border-[#e4dfd5] bg-white p-6 text-sm">{error}</p>
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3 rounded-[18px] border border-[#e4dfd5] bg-white p-5">
            <div>
              <h1 className="font-display text-[28px] leading-tight font-semibold">{data.invitation.candidate_name}</h1>
              <p className="mt-1 text-sm text-[#5a5663]">
                AI interview for <b className="text-[#1d1b24]">{data.invitation.job_title}</b> ·{" "}
                {data.invitation.experience_level} {data.invitation.target_role} questions · scheduled{" "}
                {interviewTime(data.invitation.scheduled_at)}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Pill tone={INVITATION_STATUS[data.invitation.status].tone}>{INVITATION_STATUS[data.invitation.status].label}</Pill>
              {data.invitation.meet_link && (
                <a
                  href={data.invitation.meet_link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[#ddd7cb] bg-white px-3 text-[13px] font-bold hover:border-[#b9b1a2]"
                >
                  <Video className="size-4" aria-hidden="true" /> Google Meet
                </a>
              )}
            </div>
          </div>
          <LiveInterview
            invitationId={data.invitation.id}
            firstName={data.invitation.candidate_name.split(" ")[0]}
            initialStatus={data.invitation.status}
          />
          <section className="flex flex-col gap-3 rounded-[18px] border border-[#e4dfd5] bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[17px] font-extrabold">Interview recording</h2>
              {data.invitation.has_recording && data.invitation.recording_seconds ? (
                <span className="text-[13px] text-[#5a5663]">
                  {Math.floor(data.invitation.recording_seconds / 60)} min {data.invitation.recording_seconds % 60} s
                </span>
              ) : null}
            </div>
            {data.invitation.has_recording ? (
              <>
                {/* Streamed through Skillaro; only this company can load it */}
                <video
                  src={`/api/interview-recordings/${data.invitation.id}`}
                  controls
                  playsInline
                  preload="metadata"
                  controlsList="nodownload"
                  className="w-full max-w-4xl rounded-xl bg-black"
                />
                <p className="text-[12px] text-[#5a5663]">
                  Only your company can watch this. The candidate agreed to the recording before the interview.
                </p>
              </>
            ) : (
              <p className="text-sm text-[#5a5663]">
                {data.invitation.status === "completed"
                  ? "No recording arrived for this interview (the candidate's browser couldn't record, or the upload didn't finish)."
                  : "The recording appears here when the candidate finishes the interview."}
              </p>
            )}
          </section>
          {(data.invitation.status === "in_progress" || data.answers_being_scored > 0) && (
            <p className="rounded-[18px] border border-[#ffe3a3] bg-[#fff8e6] px-5 py-3 text-sm">
              {data.answers_being_scored > 0
                ? `${data.answers_being_scored} ${data.answers_being_scored === 1 ? "answer is" : "answers are"} still being scored. Reload in a minute to see the results.`
                : "The interview hasn't finished. Answers appear here as they're scored."}{" "}
              Only your company sees these results; the candidate isn&apos;t shown any.
            </p>
          )}
          {data.report && (
            <InterviewReport
              report={data.report}
              role={data.invitation.target_role}
              level={data.invitation.experience_level}
              delivery={{}}
              learnLinks={false}
            />
          )}
        </>
      )}
    </div>
  );
}

"use client";

import { Loader2, Radio } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { liveStatus, watchLive, type LiveStatus } from "@/lib/liveInterview";

/** The company watches the interview while it runs: see and hear only, nothing is sent to the candidate. */
export function LiveInterview({ invitationId, firstName, initialStatus }: { invitationId: string; firstName: string; initialStatus: string }) {
  const router = useRouter();
  const [status, setStatus] = useState<LiveStatus | null>(null);
  const [view, setView] = useState<"off" | "connecting" | "watching">("off");
  const [error, setError] = useState("");
  const videoRef = useRef<HTMLVideoElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const seenStatus = useRef(initialStatus);

  // Whether the candidate is in the interview; the page reloads its data when the interview starts or ends
  useEffect(() => {
    let stopped = false;
    const check = async () => {
      try {
        const next = await liveStatus(invitationId);
        if (stopped) return;
        setStatus(next);
        if (next.status !== seenStatus.current) {
          seenStatus.current = next.status;
          router.refresh();
        }
      } catch {
        /* try again on the next tick */
      }
    };
    void check();
    const timer = setInterval(check, 5000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [invitationId, router]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const stop = () => {
    abortRef.current?.abort();
    if (videoRef.current) videoRef.current.srcObject = null;
    setView("off");
  };

  const watch = async () => {
    const abort = new AbortController();
    abortRef.current = abort;
    setError("");
    setView("connecting");
    try {
      const stream = await watchLive(
        invitationId,
        status?.ice_servers ?? [],
        () => {
          setView("off");
          setError("The live view stopped. If the interview is still running, watch again.");
        },
        abort.signal,
      );
      const video = videoRef.current;
      if (!video || abort.signal.aborted) return;
      video.srcObject = stream;
      setView("watching");
      await video.play().catch(() => {});
    } catch (e) {
      if (abort.signal.aborted) return;
      abort.abort();
      setView("off");
      setError(e instanceof Error ? e.message : "The live view couldn't start.");
    }
  };

  const live = !!status?.live;
  if (!live && view === "off" && (status?.status ?? initialStatus) === "completed") return null;
  return (
    <section aria-label="Live interview" className="flex flex-col gap-3 rounded-[18px] border border-[#e4dfd5] bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-[17px] font-extrabold">
          <Radio className={`size-5 ${live ? "text-[#c4231b]" : "text-[#5a5663]"}`} aria-hidden="true" /> Live interview
        </h2>
        {view === "off" ? (
          live && (
            <button
              type="button"
              onClick={watch}
              className="inline-flex min-h-10 items-center rounded-[12px] bg-[#5b3df5] px-4 text-sm font-bold text-white hover:bg-[#4a2fd0] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/30"
            >
              Watch live
            </button>
          )
        ) : (
          <button type="button" onClick={stop} className="inline-flex min-h-10 items-center rounded-[12px] border border-[#ddd7cb] bg-white px-4 text-sm font-bold hover:border-[#b9b1a2]">
            Stop watching
          </button>
        )}
      </div>
      <video ref={videoRef} controls playsInline className={`w-full max-w-4xl rounded-xl bg-black ${view === "watching" ? "" : "hidden"}`} />
      {view === "connecting" && (
        <p className="flex items-center gap-2 text-sm text-[#5a5663]">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" /> Connecting to the interview…
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm font-medium text-[#c4231b]">
          {error}
        </p>
      )}
      <p className="text-[13px] text-[#5a5663]">
        {live
          ? `${firstName} is in the interview now. They can't see or hear you, and they agreed beforehand that you may watch.`
          : `You can watch here once ${firstName} starts. This page checks every few seconds.`}
      </p>
    </section>
  );
}

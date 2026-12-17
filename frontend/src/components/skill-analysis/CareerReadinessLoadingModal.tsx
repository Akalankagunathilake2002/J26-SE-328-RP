"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { Check, Loader2 } from "lucide-react";

export const ASSESSMENT_STEPS = [
  "Preparing analysis request",
  "Validating student and target snapshots",
  "Matching student evidence against requirements",
  "Calculating readiness and skill gaps",
  "Evaluating education and experience",
  "Preparing assessment results",
] as const;

// Progression percentage corresponding to each step
const STEP_PERCENTAGES = [15, 30, 45, 60, 75, 90, 100];

const emptySubscribe = () => () => {};

export interface CareerReadinessLoadingModalProps {
  isOpen: boolean;
  onClose: () => void;
  onComplete?: () => void;
  // Optional parameters for backend API integration
  activeStepOverride?: number;
  isApiDriven?: boolean;
  isCompleted?: boolean;
}

// Reusable modal presenting the six-step assessment generation progression
export function CareerReadinessLoadingModal({
  isOpen,
  onClose,
  onComplete,
  activeStepOverride,
  isApiDriven = false,
  isCompleted,
}: CareerReadinessLoadingModalProps) {
  const isClient = useSyncExternalStore(emptySubscribe, () => true, () => false);
  const [prevIsOpen, setPrevIsOpen] = useState(false);
  // Current active step index (0 to 5 for active steps, 6 when all are complete)
  const [internalStepIndex, setInternalStepIndex] = useState(0);

  // Directly derive active step in API-driven mode without setting state in an effect
  const currentStepIndex =
    isApiDriven && typeof activeStepOverride === "number"
      ? activeStepOverride
      : internalStepIndex;

  // Reset to step 0 during render when the modal opens without triggering cascading renders
  if (isOpen !== prevIsOpen) {
    setPrevIsOpen(isOpen);
    if (isOpen) {
      setInternalStepIndex(0);
    }
  }

  // Manage body scroll lock and escape key handler
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }

    if (isOpen) {
      document.body.style.overflow = "hidden";
      window.addEventListener("keydown", handleKeyDown);
    }

    return () => {
      document.body.style.overflow = "unset";
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose]);

  // Advance steps smoothly, pausing on the final step if API is still running
  useEffect(() => {
    if (!isOpen || isApiDriven) {
      return;
    }

    let completionTimer: ReturnType<typeof setTimeout> | undefined;

    const intervalTimer = setInterval(() => {
      setInternalStepIndex((prevIndex) => {
        // If an explicit isCompleted flag was provided and API is not done, hold on step 5
        if (isCompleted === false && prevIndex >= ASSESSMENT_STEPS.length - 1) {
          return prevIndex;
        }

        const nextIndex = prevIndex + 1;

        if (nextIndex >= ASSESSMENT_STEPS.length) {
          clearInterval(intervalTimer);

          completionTimer = setTimeout(() => {
            onComplete?.();
          }, 400);

          return ASSESSMENT_STEPS.length;
        }

        return nextIndex;
      });
    }, 600);

    return () => {
      clearInterval(intervalTimer);
      if (completionTimer) {
        clearTimeout(completionTimer);
      }
    };
  }, [isOpen, isApiDriven, isCompleted, onComplete]);

  // When API completes while held on final step, finish immediately with proper timer cleanup
  useEffect(() => {
    if (isOpen && isCompleted === true && internalStepIndex >= ASSESSMENT_STEPS.length - 1) {
      let completeTimer: ReturnType<typeof setTimeout> | undefined;
      const timer = setTimeout(() => {
        setInternalStepIndex(ASSESSMENT_STEPS.length);
        completeTimer = setTimeout(() => {
          onComplete?.();
        }, 350);
      }, 200);
      return () => {
        clearTimeout(timer);
        if (completeTimer) {
          clearTimeout(completeTimer);
        }
      };
    }
  }, [isOpen, isCompleted, internalStepIndex, onComplete]);

  if (!isOpen || !isClient) {
    return null;
  }

  const percentage = STEP_PERCENTAGES[currentStepIndex] ?? 100;
  const displayStepNumber = Math.min(currentStepIndex + 1, ASSESSMENT_STEPS.length);

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="career-readiness-loading-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/55 p-3 backdrop-blur-[2px] sm:p-4"
      onClick={onClose}
    >
      {/* Modal Dialog Card */}
      <div
        className="relative flex w-full max-w-[400px] flex-col overflow-hidden rounded-[24px] border border-[#e4dfd5] bg-[#fcfbf8] p-6 shadow-[0_24px_60px_-20px_rgba(20,20,19,0.32)]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header Title and Description */}
        <div>
          <h3
            id="career-readiness-loading-title"
            className="font-display text-xl font-semibold leading-snug tracking-tight text-[#141413]"
          >
            Creating your readiness assessment
          </h3>
          <p className="mt-1 text-xs font-medium leading-relaxed text-[#5f5f5f]">
            We are analyzing your profile data against the target requirements.
          </p>
        </div>

        <div className="my-4 h-px w-full bg-[#e4dfd5]" />

        {/* 6 Vertically Stacked Steps */}
        <div className="flex flex-col gap-3">
          {ASSESSMENT_STEPS.map((stepLabel, index) => {
            const isCompleted = index < currentStepIndex;
            const isActive = index === currentStepIndex && currentStepIndex < ASSESSMENT_STEPS.length;

            return (
              <div key={stepLabel} className="flex items-center gap-3">
                {isCompleted ? (
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-[#dcf5e3] text-[#14592f]">
                    <Check className="size-3.5 stroke-[2.5]" aria-hidden="true" />
                  </span>
                ) : isActive ? (
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-[#5b3df5] text-white">
                    <Loader2 className="size-3.5 animate-spin stroke-[2.5]" aria-hidden="true" />
                  </span>
                ) : (
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-full border border-[#d9d3c6] bg-white" />
                )}

                <span
                  className={`text-[13px] leading-tight transition-colors ${
                    isActive
                      ? "font-semibold text-[#4a2fd0]"
                      : isCompleted
                        ? "font-semibold text-[#141413]"
                        : "font-medium text-[#8b867d]"
                  }`}
                >
                  {stepLabel}
                </span>
              </div>
            );
          })}
        </div>

        {/* Progress Percentage and Step Counter */}
        <div className="mt-5 flex flex-col gap-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-[#141413]">{percentage}% Complete</span>
            <span className="font-medium text-[#5f5f5f]">
              Step {displayStepNumber} of {ASSESSMENT_STEPS.length}
            </span>
          </div>

          <div
            className="h-2.5 w-full overflow-hidden rounded-full bg-[#ebe9e3]"
            role="progressbar"
            aria-valuenow={percentage}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="h-full rounded-full bg-[#5b3df5] transition-all duration-500 ease-out"
              style={{ width: `${percentage}%` }}
            />
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
}


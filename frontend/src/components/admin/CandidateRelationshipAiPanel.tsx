"use client";

import { useState } from "react";
import { AlertCircle, ChevronDown, ChevronUp, Sparkles, Wand2 } from "lucide-react";

import type {
  CandidateRelationshipAnalysisItem,
  RelationshipAssessmentOutcome,
} from "@/lib/ssksApi";
import { Button, StatusBadge } from "@/components/admin/ui";
import { formatRelationshipType } from "./CandidateRefineModal";
import { formatDateTime } from "./candidateEntityHelpers";

export interface CandidateRelationshipAiPanelProps {
  isPending: boolean;
  latestAnalysis: CandidateRelationshipAnalysisItem | null;
  history: CandidateRelationshipAnalysisItem[];
  isLoadingHistory: boolean;
  isAnalyzing: boolean;
  analysisError: string | null;
  onTriggerAnalyze: () => void;
  onUseSuggestion?: (analysis: CandidateRelationshipAnalysisItem) => void;
}

export function formatRelationshipAiOutcomeLabel(
  outcome: RelationshipAssessmentOutcome | null | undefined,
): string {
  switch (outcome) {
    case "PROPOSE_RELATIONSHIP":
      return "Propose Relationship";
    case "NO_RELATION":
      return "No Relation";
    case "INSUFFICIENT_EVIDENCE":
      return "Insufficient Evidence";
    case "NEEDS_REVIEW":
      return "Needs Review";
    default:
      return "Unknown";
  }
}

export function extractRelationshipEvidenceList(
  analysis: CandidateRelationshipAnalysisItem | null | undefined,
): { evidence: string[]; uncertaintyNotes: string | null } {
  if (!analysis?.supporting_evidence) {
    return { evidence: [], uncertaintyNotes: null };
  }
  if (Array.isArray(analysis.supporting_evidence)) {
    return { evidence: analysis.supporting_evidence, uncertaintyNotes: null };
  }
  return {
    evidence: Array.isArray(analysis.supporting_evidence.evidence)
      ? analysis.supporting_evidence.evidence
      : [],
    uncertaintyNotes: analysis.supporting_evidence.uncertainty_notes ?? null,
  };
}

export function CandidateRelationshipAiPanel({
  isPending,
  latestAnalysis,
  history,
  isLoadingHistory,
  isAnalyzing,
  analysisError,
  onTriggerAnalyze,
  onUseSuggestion,
}: CandidateRelationshipAiPanelProps) {
  const [showHistory, setShowHistory] = useState(false);

  const isCompleted = latestAnalysis?.analysis_status === "COMPLETED";
  const isFailed = latestAnalysis?.analysis_status === "FAILED";
  const canPrefill =
    isPending &&
    isCompleted &&
    Boolean(onUseSuggestion) &&
    latestAnalysis?.assessment_outcome !== "NEEDS_REVIEW";

  const { evidence, uncertaintyNotes } = extractRelationshipEvidenceList(latestAnalysis);

  const outcomeTone =
    latestAnalysis?.assessment_outcome === "PROPOSE_RELATIONSHIP"
      ? "success"
      : latestAnalysis?.assessment_outcome === "NO_RELATION"
        ? "warning"
        : "neutral";

  return (
    <section
      aria-label="Advisory AI Relationship Analysis"
      className="rounded-xl border border-[#ddd4ff] bg-[#faf8ff] p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#2f2178]">
            Advisory AI Assessment
          </h4>
          {latestAnalysis ? (
            <StatusBadge
              label={
                latestAnalysis.analysis_status === "COMPLETED"
                  ? "Analysed"
                  : latestAnalysis.analysis_status === "FAILED"
                    ? "Analysis Failed"
                    : "Pending"
              }
              tone={
                latestAnalysis.analysis_status === "COMPLETED"
                  ? "violet"
                  : latestAnalysis.analysis_status === "FAILED"
                    ? "danger"
                    : "warning"
              }
            />
          ) : (
            <StatusBadge label="Not Analysed" tone="neutral" />
          )}
        </div>

        {isPending && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onTriggerAnalyze}
            disabled={isAnalyzing}
            loading={isAnalyzing}
            leftIcon={!isAnalyzing ? <Sparkles className="size-3.5" aria-hidden="true" /> : undefined}
          >
            {isAnalyzing
              ? "Analysing..."
              : latestAnalysis
                ? "Re-analyse"
                : "Analyse Relationship"}
          </Button>
        )}
      </div>

      <p className="text-[11px] leading-relaxed text-[#5c5670]">
        Advisory recommendation only. AI never approves, rejects, assesses, or modifies canonical
        skill relationships.
      </p>

      {analysisError && (
        <div className="flex items-start gap-2 rounded-lg border border-[#f3c5ca] bg-[#fff5f6] p-2.5 text-xs text-[#8f2631]">
          <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span>{analysisError}</span>
        </div>
      )}

      {isFailed && !analysisError && (
        <div className="flex items-start gap-2 rounded-lg border border-[#f3c5ca] bg-[#fff5f6] p-2.5 text-xs text-[#8f2631]">
          <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
          <span>
            The previous AI analysis failed. You can retry analysis or complete your manual review.
          </span>
        </div>
      )}

      {isCompleted && latestAnalysis && (
        <div className="space-y-2.5 rounded-lg border border-[#e4ddf8] bg-white p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                label={formatRelationshipAiOutcomeLabel(latestAnalysis.assessment_outcome)}
                tone={outcomeTone}
              />
              {latestAnalysis.suggested_relationship_type && (
                <StatusBadge
                  label={formatRelationshipType(latestAnalysis.suggested_relationship_type)}
                  tone="violet"
                />
              )}
              {latestAnalysis.confidence_score !== null && (
                <span className="font-mono text-[11px] font-semibold text-[#17141f]">
                  Confidence: {(latestAnalysis.confidence_score * 100).toFixed(0)}%
                </span>
              )}
            </div>
            {canPrefill && onUseSuggestion && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onUseSuggestion(latestAnalysis)}
                leftIcon={<Wand2 className="size-3.5" aria-hidden="true" />}
              >
                Use AI Suggestion
              </Button>
            )}
          </div>

          {latestAnalysis.explanation && (
            <p className="leading-relaxed text-[#17141f]">{latestAnalysis.explanation}</p>
          )}

          {evidence.length > 0 && (
            <div>
              <div className="text-[11px] font-semibold text-[#5c5670]">Supporting Evidence</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-[#4a4752]">
                {evidence.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {uncertaintyNotes && (
            <p className="text-[11px] italic text-[#6f687a]">
              Uncertainty / Limitations: {uncertaintyNotes}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-3 border-t border-[#efecf7] pt-2 text-[10px] text-[#6f687a]">
            <span>
              Model: <code className="font-mono">{latestAnalysis.model_id}</code>
            </span>
            <span>
              Prompt: <code className="font-mono">{latestAnalysis.prompt_version}</code>
            </span>
            <span>Analysed: {formatDateTime(latestAnalysis.analyzed_at)}</span>
          </div>
        </div>
      )}

      {history.length > 1 && (
        <div>
          <button
            type="button"
            onClick={() => setShowHistory((v) => !v)}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#4a2fd0] hover:underline"
          >
            {showHistory ? (
              <ChevronUp className="size-3.5" aria-hidden="true" />
            ) : (
              <ChevronDown className="size-3.5" aria-hidden="true" />
            )}
            Analysis History ({history.length})
          </button>
          {showHistory && (
            <div className="mt-2 space-y-1.5">
              {history.map((item) => (
                <div
                  key={item.analysis_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#e4ddf8] bg-white px-2.5 py-1.5 text-[11px]"
                >
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-[#17141f]">{item.analysis_status}</span>
                    {item.assessment_outcome && (
                      <span className="text-[#5c5670]">
                        {formatRelationshipAiOutcomeLabel(item.assessment_outcome)}
                      </span>
                    )}
                    {item.suggested_relationship_type && (
                      <span className="font-mono text-[#4a2fd0]">
                        {item.suggested_relationship_type}
                      </span>
                    )}
                  </div>
                  <span className="text-[#6f687a]">
                    {item.model_id} · {formatDateTime(item.analyzed_at)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {isLoadingHistory && (
        <p className="text-[11px] text-[#6f687a]">Loading AI analysis history...</p>
      )}
    </section>
  );
}

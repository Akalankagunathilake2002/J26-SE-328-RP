"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Compass,
  Edit3,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";

import type {
  EngineSettingItem,
  EngineSettingsListResponse,
  EngineSettingValueType,
} from "@/lib/readinessApi";
import {
  fetchAdminReadinessSettings,
  formatReadinessAdminError,
  updateAdminReadinessSetting,
} from "@/lib/readinessAdminApi";
import {
  Button,
  ConfirmationModal,
  ErrorState,
  PageHeader,
  StatusBadge,
} from "@/components/admin/ui";

export interface ReadinessSettingsViewProps {
  initialSettingsResponse?: EngineSettingsListResponse;
  initialError?: string | null;
  embedded?: boolean;
}

interface PendingConfirmation {
  setting: EngineSettingItem;
  parsedValue: string | number | boolean;
  displayValue: string;
}

function formatDateTime(raw: string | null | undefined): string {
  if (!raw) return "Never";
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleString("en-GB", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatSettingValue(value: string | number | boolean, valueType: EngineSettingValueType) {
  if (valueType === "BOOLEAN") {
    return value ? "Enabled (true)" : "Disabled (false)";
  }
  return String(value);
}

function validateSettingInput(
  rawInput: string,
  setting: EngineSettingItem,
): { valid: true; parsed: string | number | boolean } | { valid: false; error: string } {
  const trimmed = rawInput.trim();
  if (setting.value_type === "BOOLEAN") {
    if (trimmed === "true") return { valid: true, parsed: true };
    if (trimmed === "false") return { valid: true, parsed: false };
    return { valid: false, error: "Select true or false for this boolean setting." };
  }

  if (setting.value_type === "INTEGER") {
    if (!/^-?\d+$/.test(trimmed)) {
      return { valid: false, error: "Enter a whole integer value without decimals." };
    }
    const num = Number.parseInt(trimmed, 10);
    if (!Number.isSafeInteger(num)) {
      return { valid: false, error: "Integer value is outside supported bounds." };
    }
    if (setting.min_value !== null && num < setting.min_value) {
      return {
        valid: false,
        error: `Value must be at least ${setting.min_value}.`,
      };
    }
    if (setting.max_value !== null && num > setting.max_value) {
      return {
        valid: false,
        error: `Value must be at most ${setting.max_value}.`,
      };
    }
    return { valid: true, parsed: num };
  }

  if (setting.value_type === "DECIMAL") {
    if (!trimmed) {
      return { valid: false, error: "Enter a numeric decimal value." };
    }
    const num = Number(trimmed);
    if (!Number.isFinite(num)) {
      return { valid: false, error: "Enter a valid decimal number." };
    }
    if (setting.min_value !== null && num < setting.min_value) {
      return {
        valid: false,
        error: `Value must be at least ${setting.min_value}.`,
      };
    }
    if (setting.max_value !== null && num > setting.max_value) {
      return {
        valid: false,
        error: `Value must be at most ${setting.max_value}.`,
      };
    }
    return { valid: true, parsed: num };
  }

  if (!trimmed) {
    return { valid: false, error: "Value cannot be empty." };
  }
  return { valid: true, parsed: trimmed };
}

export function ReadinessSettingsView({
  initialSettingsResponse,
  initialError = null,
  embedded = false,
}: ReadinessSettingsViewProps) {
  const [settingsResponse, setSettingsResponse] = useState<EngineSettingsListResponse | null>(
    initialSettingsResponse ?? null,
  );
  const [isLoading, setIsLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(initialError);

  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [draftValue, setDraftValue] = useState<string>("");
  const [validationError, setValidationError] = useState<string | null>(null);

  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmation | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [requiresRelogin, setRequiresRelogin] = useState(false);

  const reloadSettings = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const fresh = await fetchAdminReadinessSettings();
      setSettingsResponse(fresh);
    } catch (err) {
      const formatted = formatReadinessAdminError(
        err,
        "Failed to load Career Readiness Engine settings.",
      );
      setRequiresRelogin(formatted.requiresRelogin);
      setLoadError(`${formatted.title}: ${formatted.message}`);
    } finally {
      setIsLoading(false);
    }
  }, []);

  function startEditing(setting: EngineSettingItem) {
    setEditingKey(setting.setting_key);
    setDraftValue(String(setting.value));
    setValidationError(null);
    setSaveError(null);
    setSaveNotice(null);
  }

  function cancelEditing() {
    setEditingKey(null);
    setDraftValue("");
    setValidationError(null);
  }

  function requestSaveConfirmation(setting: EngineSettingItem) {
    const check = validateSettingInput(draftValue, setting);
    if (!check.valid) {
      setValidationError(check.error);
      return;
    }

    setValidationError(null);
    setSaveError(null);
    setPendingConfirm({
      setting,
      parsedValue: check.parsed,
      displayValue: formatSettingValue(check.parsed, setting.value_type),
    });
  }

  async function confirmSave() {
    if (!pendingConfirm) return;
    setIsSaving(true);
    setSaveError(null);

    try {
      const updated = await updateAdminReadinessSetting(
        pendingConfirm.setting.setting_key,
        pendingConfirm.parsedValue,
      );

      setSettingsResponse((prev) => {
        if (!prev) return prev;
        return {
          active_config_version: updated.active_config_version,
          settings: prev.settings.map((item) =>
            item.setting_key === updated.setting.setting_key ? updated.setting : item,
          ),
        };
      });

      setSaveNotice(
        `Saved "${updated.setting.display_name}" (${updated.setting.value}). Future readiness analyses will record configuration version ${updated.active_config_version}; existing historical analyses remain unchanged.`,
      );
      setEditingKey(null);
      setPendingConfirm(null);
    } catch (err) {
      const formatted = formatReadinessAdminError(
        err,
        "Unable to save configuration setting.",
      );
      setRequiresRelogin(formatted.requiresRelogin);
      setSaveError(formatted.message);
    } finally {
      setIsSaving(false);
    }
  }

  const allSettings = settingsResponse?.settings ?? [];
  const scoringSettings = allSettings.filter((s) => s.category === "SCORING");
  const discoverySettings = allSettings.filter((s) => s.category === "DISCOVERY");

  const renderSettingRow = (setting: EngineSettingItem) => {
    const isEditing = editingKey === setting.setting_key;
    const isDefault = String(setting.value) === String(setting.default_value);
    const hasBounds = setting.min_value !== null || setting.max_value !== null;

    return (
      <div
        key={setting.setting_key}
        className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-4 transition"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-[#17141f]">{setting.display_name}</h3>
              <span className="rounded-md border border-[#e4dfd5] bg-white px-2 py-0.5 font-mono text-[11px] text-[#6f687a]">
                {setting.setting_key}
              </span>
              <StatusBadge label={setting.value_type} tone="violet" />
              {!isDefault && <StatusBadge label="Customised" tone="warning" />}
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-[#6f687a]">{setting.description}</p>
            <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#6f687a]">
              <span>
                Default:{" "}
                <strong className="font-mono text-[#17141f]">
                  {formatSettingValue(setting.default_value, setting.value_type)}
                </strong>
              </span>
              {hasBounds && (
                <span>
                  Allowed range:{" "}
                  <strong className="font-mono text-[#17141f]">
                    {setting.min_value ?? "—"} to {setting.max_value ?? "—"}
                  </strong>
                </span>
              )}
              <span>
                Updated: {formatDateTime(setting.updated_at)}
                {setting.updated_by ? ` by ${setting.updated_by}` : ""}
              </span>
            </div>
          </div>

          <div className="flex shrink-0 flex-col items-end gap-2">
            <div className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-1.5 text-right">
              <span className="block text-[10px] font-semibold uppercase tracking-wide text-[#6f687a]">
                Current Value
              </span>
              <span className="font-mono text-sm font-bold text-[#17141f]">
                {formatSettingValue(setting.value, setting.value_type)}
              </span>
            </div>
            {!isEditing && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                leftIcon={<Edit3 className="size-3.5" aria-hidden="true" />}
                onClick={() => startEditing(setting)}
              >
                Edit
              </Button>
            )}
          </div>
        </div>

        {isEditing && (
          <div className="mt-4 rounded-xl border border-[#ddd2ff] bg-white p-4">
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-[220px] flex-1">
                <label
                  htmlFor={`setting-input-${setting.setting_key}`}
                  className="block text-xs font-semibold text-[#17141f]"
                >
                  New Value ({setting.value_type})
                </label>

                {setting.value_type === "BOOLEAN" ? (
                  <select
                    id={`setting-input-${setting.setting_key}`}
                    value={draftValue}
                    onChange={(e) => {
                      setDraftValue(e.target.value);
                      setValidationError(null);
                    }}
                    className="mt-1.5 w-full rounded-lg border border-[#d6d0c4] bg-white px-3 py-2 text-sm text-[#17141f] focus:border-[#5b3df5] focus:outline-none"
                  >
                    <option value="true">Enabled (true)</option>
                    <option value="false">Disabled (false)</option>
                  </select>
                ) : (
                  <input
                    id={`setting-input-${setting.setting_key}`}
                    type={
                      setting.value_type === "INTEGER" || setting.value_type === "DECIMAL"
                        ? "number"
                        : "text"
                    }
                    step={
                      setting.value_type === "INTEGER"
                        ? "1"
                        : setting.value_type === "DECIMAL"
                          ? "0.01"
                          : undefined
                    }
                    min={setting.min_value ?? undefined}
                    max={setting.max_value ?? undefined}
                    value={draftValue}
                    onChange={(e) => {
                      setDraftValue(e.target.value);
                      setValidationError(null);
                    }}
                    className="mt-1.5 w-full rounded-lg border border-[#d6d0c4] bg-white px-3 py-2 font-mono text-sm text-[#17141f] focus:border-[#5b3df5] focus:outline-none"
                  />
                )}
              </div>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={cancelEditing}
                >
                  Cancel
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  onClick={() => requestSaveConfirmation(setting)}
                >
                  Save Setting
                </Button>
              </div>
            </div>

            {validationError && (
              <p className="mt-2 flex items-center gap-1.5 text-xs font-medium text-[#b42318]">
                <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
                {validationError}
              </p>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {!embedded ? (
        <PageHeader
          eyebrow="Readiness Engine"
          breadcrumbs={[
            { label: "Admin", href: "/admin" },
            { label: "Readiness Engine", href: "/admin/readiness" },
            { label: "Settings" },
          ]}
          title={
            <>
              Readiness Engine <em className="text-[#5b3df5]">Settings</em>
            </>
          }
          description="Manage persistent scoring coverage credits and candidate discovery thresholds for the Career Readiness Engine (C03). Updates apply only to future evaluations."
          actions={
            <>
              {settingsResponse && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[#ddd2ff] bg-[#f7f5ff] px-3 py-1.5 font-mono text-xs font-semibold text-[#4a2fd0]">
                  Active Snapshot: {settingsResponse.active_config_version}
                </span>
              )}
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void reloadSettings()}
                disabled={isLoading}
                leftIcon={
                  <RotateCcw
                    className={`size-3.5 ${isLoading ? "animate-spin" : ""}`}
                    aria-hidden="true"
                  />
                }
              >
                Refresh
              </Button>
            </>
          }
        />
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e4dfd5] bg-white px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-[#17141f]">
              Career Readiness Engine (C03)
            </h2>
            <p className="text-xs text-[#6f687a]">
              Persistent scoring coverage credits and candidate discovery thresholds.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {settingsResponse && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#ddd2ff] bg-[#f7f5ff] px-3 py-1.5 font-mono text-xs font-semibold text-[#4a2fd0]">
                Active Snapshot: {settingsResponse.active_config_version}
              </span>
            )}
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void reloadSettings()}
              disabled={isLoading}
              leftIcon={
                <RotateCcw
                  className={`size-3.5 ${isLoading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              }
            >
              Refresh
            </Button>
          </div>
        </div>
      )}

      <div className="flex items-start gap-3 rounded-2xl border border-[#e4dfd5] bg-white px-5 py-4 text-xs text-[#6f687a]">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
        <div className="space-y-1 leading-relaxed">
          <p className="font-semibold text-[#17141f]">
            Immutable Historical Analysis Safeguard
          </p>
          <p>
            Changing a setting persists immediately in the Career Readiness Engine (C03) database
            and stamps new assessments with a configuration snapshot identifier. Completed
            historical analyses are never recalculated or overwritten when settings change.
          </p>
        </div>
      </div>

      {requiresRelogin && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] px-4 py-3 text-xs text-[#8f2631]">
          <span>Your administrator session expired or lacks permission to modify settings.</span>
          <Link href="/login?next=/admin/readiness/settings" className="font-semibold underline">
            Sign in again
          </Link>
        </div>
      )}

      {saveNotice && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-2xl border border-[#b9e1cc] bg-[#f2fbf6] px-5 py-3.5 text-xs text-[#1d5e3a]"
        >
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p className="leading-relaxed">{saveNotice}</p>
        </div>
      )}

      {loadError ? (
        <ErrorState
          title="Unable to Load Readiness Settings"
          message={loadError}
          onRetry={() => void reloadSettings()}
        />
      ) : (
        <div className="space-y-6">
          <section className="rounded-2xl border border-[#e4dfd5] bg-white p-6">
            <div className="flex items-center gap-2.5">
              <div className="flex size-9 items-center justify-center rounded-xl bg-[#ede8fd] text-[#5b3df5]">
                <SlidersHorizontal className="size-4" aria-hidden="true" />
              </div>
              <div>
                <h2 className="font-[family-name:var(--font-fraunces)] text-lg font-bold text-[#17141f]">
                  Scoring &amp; Relationship Coverage Credits
                </h2>
                <p className="text-xs text-[#6f687a]">
                  Coverage credit coefficients applied when verified skills in Student Skill Profile
                  (C02) match or relate via Shared Skill Knowledge Service (SSKS) relationships.
                </p>
              </div>
            </div>

            <div className="mt-4 space-y-3">
              {scoringSettings.length === 0 ? (
                <p className="text-xs text-[#6f687a]">No scoring settings returned.</p>
              ) : (
                scoringSettings.map(renderSettingRow)
              )}
            </div>
          </section>

          <section className="rounded-2xl border border-[#e4dfd5] bg-white p-6">
            <div className="flex items-center gap-2.5">
              <div className="flex size-9 items-center justify-center rounded-xl bg-[#ede8fd] text-[#5b3df5]">
                <Compass className="size-4" aria-hidden="true" />
              </div>
              <div>
                <h2 className="font-[family-name:var(--font-fraunces)] text-lg font-bold text-[#17141f]">
                  Candidate Discovery Configuration
                </h2>
                <p className="text-xs text-[#6f687a]">
                  Similarity thresholds, submission caps, and timeout guardrails used when proposing
                  missing market skills to Shared Skill Knowledge Service (SSKS).
                </p>
              </div>
            </div>

            <div className="mt-4 space-y-3">
              {discoverySettings.length === 0 ? (
                <p className="text-xs text-[#6f687a]">No discovery settings returned.</p>
              ) : (
                discoverySettings.map(renderSettingRow)
              )}
            </div>
          </section>
        </div>
      )}

      <ConfirmationModal
        open={Boolean(pendingConfirm)}
        title="Confirm Configuration Update"
        confirmLabel="Save Change"
        cancelLabel="Cancel"
        isLoading={isSaving}
        error={saveError}
        onCancel={() => {
          setPendingConfirm(null);
          setSaveError(null);
        }}
        onConfirm={() => void confirmSave()}
        description={
          pendingConfirm ? (
            <div className="space-y-2 text-xs leading-relaxed">
              <p>
                Update{" "}
                <strong className="text-[#17141f]">{pendingConfirm.setting.display_name}</strong>{" "}
                from{" "}
                <code className="rounded bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[#17141f]">
                  {formatSettingValue(
                    pendingConfirm.setting.value,
                    pendingConfirm.setting.value_type,
                  )}
                </code>{" "}
                to{" "}
                <code className="rounded bg-[#ede8fd] px-1.5 py-0.5 font-mono font-semibold text-[#5b3df5]">
                  {pendingConfirm.displayValue}
                </code>
                ?
              </p>
              <p className="text-[#6f687a]">
                This change will take effect immediately for upcoming readiness assessments and
                candidate discovery runs. Previously completed analyses will not be altered.
              </p>
            </div>
          ) : null
        }
      />
    </div>
  );
}

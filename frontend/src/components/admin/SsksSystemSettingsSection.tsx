"use client";

import { useCallback, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Edit3,
  GitBranch,
  KeyRound,
  Layers,
  RotateCcw,
} from "lucide-react";

import {
  fetchSsksSettings,
  updateSsksSetting,
  type SsksSettingCategory,
  type SsksSettingValueType,
  type SsksSystemSettingItem,
  type SsksSystemSettingsListResponse,
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  ErrorState,
  StatusBadge,
} from "@/components/admin/ui";

export interface SsksSystemSettingsSectionProps {
  category: SsksSettingCategory;
  initialResponse?: SsksSystemSettingsListResponse | null;
  initialError?: string | null;
}

interface PendingConfirmation {
  setting: SsksSystemSettingItem;
  parsedValue: string | number | boolean;
  displayValue: string;
}

const CATEGORY_META: Record<
  SsksSettingCategory,
  {
    title: string;
    subtitle: string;
    icon: typeof Cpu;
  }
> = {
  AI_PROVIDER: {
    title: "Shared AI Provider Configuration",
    subtitle:
      "Shared Gemini model, request timeout, and retry settings used across SSKS advisory pipelines. API keys remain managed via server environment variables.",
    icon: Cpu,
  },
  ENTITY_ANALYSIS: {
    title: "SSKS Candidate Entity Analysis",
    subtitle:
      "Batch size, input character budget, and canonical context retrieval depth for candidate skill and role analysis.",
    icon: Layers,
  },
  RELATIONSHIP_ANALYSIS: {
    title: "SSKS Candidate Relationship Analysis",
    subtitle:
      "Batch size, input character budget, and canonical relationship context retrieval depth for candidate relationship analysis.",
    icon: GitBranch,
  },
};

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

function validateSsksSettingInput(
  raw: string,
  setting: SsksSystemSettingItem,
): { ok: true; value: string | number | boolean; display: string } | { ok: false; error: string } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: false, error: "A value is required." };
  }

  if (setting.value_type === "BOOLEAN") {
    const lower = trimmed.toLowerCase();
    if (lower !== "true" && lower !== "false") {
      return { ok: false, error: "Enter either 'true' or 'false'." };
    }
    const boolVal = lower === "true";
    return { ok: true, value: boolVal, display: boolVal ? "true" : "false" };
  }

  if (setting.value_type === "INTEGER") {
    if (!/^-?\d+$/.test(trimmed)) {
      return { ok: false, error: "Enter a whole integer value." };
    }
    const intVal = Number(trimmed);
    if (!Number.isSafeInteger(intVal)) {
      return { ok: false, error: "Integer value is out of safe range." };
    }
    if (setting.min_value !== null && intVal < setting.min_value) {
      return { ok: false, error: `Value must be at least ${setting.min_value}.` };
    }
    if (setting.max_value !== null && intVal > setting.max_value) {
      return { ok: false, error: `Value must be at most ${setting.max_value}.` };
    }
    return { ok: true, value: intVal, display: String(intVal) };
  }

  if (setting.value_type === "DECIMAL") {
    const decVal = Number(trimmed);
    if (!Number.isFinite(decVal)) {
      return { ok: false, error: "Enter a valid finite decimal number." };
    }
    if (setting.min_value !== null && decVal < setting.min_value) {
      return { ok: false, error: `Value must be at least ${setting.min_value}.` };
    }
    if (setting.max_value !== null && decVal > setting.max_value) {
      return { ok: false, error: `Value must be at most ${setting.max_value}.` };
    }
    const rounded = Number(decVal.toFixed(6));
    return { ok: true, value: rounded, display: String(rounded) };
  }

  if (
    setting.setting_key === "AI_PROVIDER_MODEL" &&
    !/^[A-Za-z0-9][A-Za-z0-9._-]{1,99}$/.test(trimmed)
  ) {
    return {
      ok: false,
      error: "Model identifier must be 2–100 alphanumeric, '.', '_', or '-' characters.",
    };
  }

  return { ok: true, value: trimmed, display: trimmed };
}

function formatValue(value: string | number | boolean, type: SsksSettingValueType): string {
  if (type === "BOOLEAN") {
    return value ? "Enabled (true)" : "Disabled (false)";
  }
  return String(value);
}

export function SsksSystemSettingsSection({
  category,
  initialResponse = null,
  initialError = null,
}: SsksSystemSettingsSectionProps) {
  const [response, setResponse] = useState<SsksSystemSettingsListResponse | null>(
    initialResponse,
  );
  const [loadError, setLoadError] = useState<string | null>(initialError);
  const [isLoading, setIsLoading] = useState(false);

  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [draftValue, setDraftValue] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirmation | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const meta = CATEGORY_META[category];
  const CategoryIcon = meta.icon;

  const reload = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const next = await fetchSsksSettings();
      setResponse(next);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load SSKS settings.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  const startEdit = (setting: SsksSystemSettingItem) => {
    setEditingKey(setting.setting_key);
    setDraftValue(String(setting.value));
    setValidationError(null);
    setSaveError(null);
    setSaveNotice(null);
  };

  const cancelEdit = () => {
    setEditingKey(null);
    setDraftValue("");
    setValidationError(null);
    setSaveError(null);
  };

  const handleRequestSave = (setting: SsksSystemSettingItem) => {
    const validated = validateSsksSettingInput(draftValue, setting);
    if (!validated.ok) {
      setValidationError(validated.error);
      return;
    }
    setValidationError(null);
    setSaveError(null);
    setPendingConfirm({
      setting,
      parsedValue: validated.value,
      displayValue: validated.display,
    });
  };

  const confirmSave = async () => {
    if (!pendingConfirm) return;
    setIsSaving(true);
    setSaveError(null);
    try {
      const updated = await updateSsksSetting(
        pendingConfirm.setting.setting_key,
        pendingConfirm.parsedValue,
      );
      setResponse((prev) => {
        if (!prev) {
          return {
            settings: [updated.setting],
            ai_provider_status: updated.ai_provider_status,
          };
        }
        return {
          settings: prev.settings.map((item) =>
            item.setting_key === updated.setting.setting_key ? updated.setting : item,
          ),
          ai_provider_status: updated.ai_provider_status,
        };
      });
      setSaveNotice(
        `Saved "${updated.setting.display_name}" (${updated.setting.value}). SSKS configuration updated.`,
      );
      setEditingKey(null);
      setPendingConfirm(null);
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Unable to update SSKS setting.");
    } finally {
      setIsSaving(false);
    }
  };

  const items = (response?.settings ?? []).filter((item) => item.category === category);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e4dfd5] bg-white px-5 py-3.5">
        <div className="flex items-start gap-2.5">
          <CategoryIcon className="mt-0.5 size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-[#17141f]">{meta.title}</h2>
            <p className="text-xs text-[#6f687a]">{meta.subtitle}</p>
          </div>
        </div>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => void reload()}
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

      {category === "AI_PROVIDER" && response?.ai_provider_status && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e4dfd5] bg-white px-5 py-3.5 text-xs">
          <div className="flex items-center gap-2.5">
            <KeyRound className="size-4 text-[#5b3df5]" aria-hidden="true" />
            <div>
              <p className="font-semibold text-[#17141f]">
                Provider: {response.ai_provider_status.provider}
              </p>
              <p className="text-[#6f687a]">
                API credentials are stored exclusively in server environment variables and are
                never exposed or editable through the admin UI.
              </p>
            </div>
          </div>
          <StatusBadge
            label={
              response.ai_provider_status.api_key_configured
                ? "API Key Configured"
                : "API Key Missing"
            }
            tone={response.ai_provider_status.api_key_configured ? "success" : "danger"}
          />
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
          title="Unable to load SSKS settings"
          message={loadError}
          onRetry={() => void reload()}
        />
      ) : (
        <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
          {items.length === 0 ? (
            <p className="text-xs text-[#6f687a]">
              No settings available for this category. Ensure SSKS migration 012 is applied.
            </p>
          ) : (
            <div className="grid gap-3">
              {items.map((setting) => {
                const isEditing = editingKey === setting.setting_key;
                const hasBounds = setting.min_value !== null || setting.max_value !== null;

                return (
                  <div
                    key={setting.setting_key}
                    className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-4 transition"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-semibold text-[#17141f]">
                            {setting.display_name}
                          </h3>
                          <span className="rounded-md border border-[#e4dfd5] bg-white px-2 py-0.5 font-mono text-[11px] text-[#6f687a]">
                            {setting.setting_key}
                          </span>
                          <StatusBadge label={setting.value_type} tone="violet" />
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-[#6f687a]">
                          {setting.description}
                        </p>
                        <div className="mt-2.5 flex flex-wrap items-center gap-4 text-[11px] text-[#6f687a]">
                          {hasBounds && (
                            <span>
                              Safety Limits:{" "}
                              <strong className="font-mono text-[#17141f]">
                                {setting.min_value ?? "—"} – {setting.max_value ?? "—"}
                              </strong>
                            </span>
                          )}
                          <span>
                            Last Updated:{" "}
                            <strong className="text-[#17141f]">
                              {formatDateTime(setting.updated_at)}
                            </strong>
                          </span>
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-3">
                        {!isEditing && (
                          <>
                            <div className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-1.5 text-right">
                              <div className="text-[10px] font-medium uppercase tracking-wider text-[#8e8899]">
                                Current Value
                              </div>
                              <div className="font-mono text-sm font-semibold text-[#17141f]">
                                {formatValue(setting.value, setting.value_type)}
                              </div>
                            </div>
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              onClick={() => startEdit(setting)}
                              leftIcon={<Edit3 className="size-3.5" aria-hidden="true" />}
                            >
                              Edit
                            </Button>
                          </>
                        )}
                      </div>
                    </div>

                    {isEditing && (
                      <div className="mt-4 border-t border-[#e4dfd5] pt-4">
                        <div className="flex flex-wrap items-end gap-3">
                          <div className="min-w-[220px] flex-1">
                            <label
                              htmlFor={`ssks-setting-input-${setting.setting_key}`}
                              className="block text-xs font-semibold text-[#17141f]"
                            >
                              New value ({setting.value_type.toLowerCase()})
                            </label>
                            <input
                              id={`ssks-setting-input-${setting.setting_key}`}
                              type="text"
                              value={draftValue}
                              onChange={(e) => {
                                setDraftValue(e.target.value);
                                setValidationError(null);
                              }}
                              className="mt-1 w-full rounded-lg border border-[#d6d0c4] bg-white px-3 py-2 font-mono text-sm text-[#17141f] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/20"
                            />
                          </div>
                          <div className="flex items-center gap-2">
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              onClick={cancelEdit}
                              disabled={isSaving}
                            >
                              Cancel
                            </Button>
                            <Button
                              type="button"
                              variant="primary"
                              size="sm"
                              onClick={() => handleRequestSave(setting)}
                              disabled={isSaving}
                            >
                              Save Change
                            </Button>
                          </div>
                        </div>

                        {validationError && (
                          <p className="mt-2 flex items-center gap-1.5 text-xs text-[#b42318]">
                            <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
                            {validationError}
                          </p>
                        )}
                        {saveError && (
                          <p className="mt-2 flex items-center gap-1.5 text-xs text-[#b42318]">
                            <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
                            {saveError}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      <ConfirmationModal
        open={pendingConfirm !== null}
        title="Confirm SSKS Setting Update"
        description={
          pendingConfirm ? (
            <div className="space-y-2 text-xs">
              <p>
                Update <strong>{pendingConfirm.setting.display_name}</strong> (
                <code className="font-mono">{pendingConfirm.setting.setting_key}</code>) from{" "}
                <code className="font-mono font-semibold">
                  {String(pendingConfirm.setting.value)}
                </code>{" "}
                to <code className="font-mono font-semibold">{pendingConfirm.displayValue}</code>?
              </p>
              <p className="text-[#6f687a]">
                This change persists in <code>ssks.system_settings</code> and is validated against
                server-side safety limits.
              </p>
            </div>
          ) : (
            ""
          )
        }
        confirmLabel="Apply Setting"
        variant="default"
        isLoading={isSaving}
        onConfirm={() => void confirmSave()}
        onCancel={() => {
          if (!isSaving) setPendingConfirm(null);
        }}
      />
    </div>
  );
}

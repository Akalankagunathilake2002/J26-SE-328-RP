"use client";

import { useActionState, useEffect, useRef, useState, useTransition } from "react";

import { createUser, deleteUser, resetUserPassword, setUserRole, type CreateState } from "@/app/actions/users";
import { PasswordInput } from "@/components/ui/PasswordInput";

type Role = "user" | "hr" | "admin";

const ROLE_OPTIONS: { value: Role; label: string }[] = [
  { value: "user", label: "Student" },
  { value: "hr", label: "Company" },
  { value: "admin", label: "Admin" },
];

const field =
  "w-full rounded-[10px] border border-[#ddd7cb] bg-white px-3 py-2 text-sm text-[#1d1b24] outline-none focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15";

/** The role menu on a user's row: changes the role straight away (the auth service refuses unsafe changes) */
export function RoleSelect({ userId, role, isSelf, name }: { userId: string; role: string; isSelf: boolean; name: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <span className="flex flex-col gap-1">
      <select
        aria-label={`Role of ${name}`}
        defaultValue={role}
        disabled={pending || isSelf}
        title={isSelf ? "You can't change your own role" : undefined}
        onChange={(e) => {
          const next = e.target.value as Role;
          const select = e.currentTarget;
          if (next === "admin" && !window.confirm(`Make ${name} an admin? Admins can manage every account.`)) {
            select.value = role;
            return;
          }
          setError(null);
          start(async () => {
            const result = await setUserRole(userId, next);
            if (result.error) {
              setError(result.error);
              select.value = role;
            }
          });
        }}
        className="min-h-9 w-full rounded-[10px] border border-[#ddd7cb] bg-white px-2 text-[13px] font-bold text-[#24212c] disabled:cursor-not-allowed disabled:opacity-60"
      >
        {ROLE_OPTIONS.map((r) => (
          <option key={r.value} value={r.value}>
            {r.label}
          </option>
        ))}
      </select>
      {error && (
        <span role="alert" className="max-w-[240px] text-xs font-medium text-[#c4231b]">
          {error}
        </span>
      )}
    </span>
  );
}

/** Sets a new temporary password and shows it once, so the admin can pass it on */
export function ResetPasswordButton({ userId, name }: { userId: string; name: string }) {
  const [pending, start] = useTransition();
  const [password, setPassword] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  if (password) {
    return (
      <span className="inline-flex flex-wrap items-center gap-1.5 rounded-[10px] border border-[#c9b8ff] bg-[#f7f5ff] px-2.5 py-1.5 text-[13px]">
        <span className="text-[#5a5663]">New password:</span>
        <code className="font-bold text-[#3d24b8]">{password}</code>
        <button
          type="button"
          onClick={() => navigator.clipboard?.writeText(password).then(() => setCopied(true))}
          className="font-bold text-[#4a2fd0] underline-offset-2 hover:underline"
        >
          {copied ? "Copied" : "Copy"}
        </button>
        <button type="button" onClick={() => setPassword(null)} className="text-[#5a5663] hover:text-[#1d1b24]" aria-label="Hide password">
          ✕
        </button>
      </span>
    );
  }
  return (
    <span className="inline-flex flex-col gap-1">
      <button
        type="button"
        disabled={pending}
        onClick={() => {
          if (!window.confirm(`Reset ${name}'s password? Their old password stops working, and you'll see a new one to pass on.`)) return;
          setError(null);
          start(async () => {
            const result = await resetUserPassword(userId);
            if (result.error) setError(result.error);
            else if (result.password) setPassword(result.password);
          });
        }}
        className="inline-flex min-h-9 items-center rounded-[10px] border border-[#ddd7cb] bg-white px-3 text-[13px] font-bold text-[#24212c] hover:border-[#b9b1a2] disabled:cursor-wait disabled:opacity-60"
      >
        {pending ? "Resetting…" : "Reset password"}
      </button>
      {error && (
        <span role="alert" className="max-w-[240px] text-xs font-medium text-[#c4231b]">
          {error}
        </span>
      )}
    </span>
  );
}

export function DeleteUserButton({ userId, name, isSelf }: { userId: string; name: string; isSelf: boolean }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  if (isSelf) return <span aria-hidden="true" />; // keeps the row's action columns aligned
  return (
    <span className="inline-flex flex-col gap-1">
      <button
        type="button"
        disabled={pending}
        onClick={() => {
          if (
            !window.confirm(
              `Delete ${name}'s account? They can't log in any more. This can't be undone. Data other parts of Skillaro hold about them (profile, interviews, applications) isn't deleted.`,
            )
          )
            return;
          setError(null);
          start(async () => {
            const result = await deleteUser(userId);
            if (result.error) setError(result.error);
          });
        }}
        className="inline-flex min-h-9 items-center rounded-[10px] px-3 text-[13px] font-bold text-[#c4231b] hover:bg-[#fff1f0] disabled:cursor-wait disabled:opacity-60"
      >
        {pending ? "Deleting…" : "Delete"}
      </button>
      {error && (
        <span role="alert" className="max-w-[240px] text-xs font-medium text-[#c4231b]">
          {error}
        </span>
      )}
    </span>
  );
}

export function CreateUserForm() {
  const [open, setOpen] = useState(false);
  const [showNotice, setShowNotice] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  // A created account closes the dialog and leaves a note next to the button
  const [state, action, pending] = useActionState<CreateState, FormData>(async (previous, formData) => {
    const result = await createUser(previous, formData);
    if (result?.created) {
      formRef.current?.reset();
      setShowNotice(true);
      setOpen(false);
    }
    return result;
  }, undefined);
  const notice = showNotice && state?.created ? `Account created for ${state.created}.` : null;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const err = (name: string) =>
    state?.errors?.[name] && <span className="text-xs font-medium text-[#c4231b]">{state.errors[name]}</span>;

  return (
    <div className="flex flex-col items-end gap-1.5">
      <button
        type="button"
        onClick={() => {
          setShowNotice(false);
          setOpen(true);
        }}
        className="inline-flex min-h-11 items-center gap-1.5 rounded-[12px] bg-[#5b3df5] px-4 text-sm font-bold whitespace-nowrap text-white shadow-[0_8px_20px_-8px_rgba(91,61,245,0.6)] hover:bg-[#4a2fd0] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/30"
      >
        <span aria-hidden="true" className="text-lg leading-none">+</span> Add a user
      </button>
      {notice && (
        <span role="status" className="text-[13px] font-bold text-[#1f7a3a]">
          {notice}
        </span>
      )}

      <dialog
        ref={dialogRef}
        onClose={() => setOpen(false)}
        onClick={(e) => e.target === dialogRef.current && setOpen(false)}
        aria-labelledby="add-user-title"
        className="m-auto w-[min(560px,calc(100vw-32px))] rounded-[20px] border border-[#e4dfd5] bg-white p-0 text-[#1d1b24] shadow-2xl backdrop:bg-[#1d1b24]/40"
      >
        <form ref={formRef} action={action} className="flex flex-col gap-4 p-6">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 id="add-user-title" className="text-xl font-extrabold">
                Add a user
              </h2>
              <p className="mt-0.5 text-[13px] text-[#5a5663]">They can sign in straight away with this email and password.</p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close"
              className="grid size-8 place-items-center rounded-full text-[#5a5663] hover:bg-[#f4f1ea] hover:text-[#1d1b24]"
            >
              ✕
            </button>
          </div>
          <label className="flex flex-col gap-1 text-[13px] font-bold">
            Full name
            <input name="fullName" defaultValue={state?.values?.fullName} className={field} autoComplete="off" required minLength={2} />
            {err("fullName")}
          </label>
          <label className="flex flex-col gap-1 text-[13px] font-bold">
            Email
            <input name="email" type="email" defaultValue={state?.values?.email} className={field} autoComplete="off" required />
            {err("email")}
          </label>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              Password
              <PasswordInput name="password" className={field} autoComplete="new-password" placeholder="At least 8 characters" required minLength={8} />
              {err("password")}
            </label>
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              Role
              <select name="role" defaultValue={state?.values?.role ?? "user"} className={field}>
                {ROLE_OPTIONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
              {err("role")}
            </label>
          </div>
          <p className="text-xs text-[#5a5663]">Pass the password on privately. You can reset it later from the list.</p>
          {state?.message && (
            <p role="alert" className="text-sm font-medium text-[#c4231b]">
              {state.message}
            </p>
          )}
          <div className="flex justify-end gap-2 border-t border-[#efebe3] pt-4">
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="min-h-10 rounded-[12px] border border-[#ddd7cb] bg-white px-4 text-sm font-bold hover:border-[#b9b1a2]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={pending}
              className="min-h-10 rounded-[12px] bg-[#5b3df5] px-4 text-sm font-bold text-white hover:bg-[#4a2fd0] disabled:cursor-wait disabled:opacity-60"
            >
              {pending ? "Creating…" : "Create account"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}

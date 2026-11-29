"use client";

import { useActionState, useRef, useState, type ReactNode } from "react";

import { changePassword, updateProfile, type AccountFormState } from "@/app/actions/account";
import { PasswordInput } from "@/components/ui/PasswordInput";

const inputClass = (error?: string) =>
  `h-12 w-full rounded-xl border bg-[#faf9f6] px-4 text-[16px] outline-none transition-[border-color,box-shadow,background-color] focus:bg-white focus:ring-4 ${
    error ? "border-[#c4231b] focus:ring-[#c4231b]/15" : "border-[#e4dfd5] focus:border-[#6d4aff] focus:ring-[#6d4aff]/15"
  }`;

function Field({
  label,
  name,
  error,
  hint,
  children,
}: {
  label: string;
  name: string;
  error?: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={name} className="text-[15px] font-semibold">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${name}-error`} className="text-[14px] font-medium text-[#c4231b]">
          {error}
        </p>
      ) : (
        hint && (
          <p id={`${name}-hint`} className="text-[14px] text-[#5a5663]">
            {hint}
          </p>
        )
      )}
    </div>
  );
}

function Status({ state }: { state: AccountFormState }) {
  if (state?.message)
    return (
      <p role="alert" className="rounded-xl border border-[#f5c2d6] bg-[#ffeef5] px-4 py-3 text-[15px] font-medium text-[#7a1048]">
        {state.message}
      </p>
    );
  if (state?.saved)
    return (
      <p role="status" className="rounded-xl border border-[#bfe7c9] bg-[#effbf2] px-4 py-3 text-[15px] font-medium text-[#1f6a33]">
        {state.saved}
      </p>
    );
  return null;
}

function SaveButton({ pending, label, pendingLabel }: { pending: boolean; label: string; pendingLabel: string }) {
  return (
    <button
      type="submit"
      disabled={pending}
      className="inline-flex h-12 items-center justify-center self-start rounded-xl bg-[#5b3df5] px-6 text-[15px] font-bold text-white shadow-[0_8px_20px_-8px_rgba(91,61,245,0.6)] transition hover:bg-[#4a2fd0] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/30 disabled:cursor-wait disabled:opacity-60"
    >
      {pending ? pendingLabel : label}
    </button>
  );
}

export function ProfileForm({ fullName, email }: { fullName: string; email: string }) {
  const [state, action, pending] = useActionState(updateProfile, undefined);
  // The saved email: after a successful change it is the new one
  const savedEmail = state?.saved && state.values?.email ? state.values.email : email;
  const [emailInput, setEmailInput] = useState(email);
  const emailChanged = emailInput.trim().toLowerCase() !== savedEmail.toLowerCase();
  const errors = state?.errors ?? {};

  return (
    <form action={action} noValidate className="flex flex-col gap-5">
      <Field label="Full name" name="fullName" error={errors.fullName}>
        <input
          id="fullName"
          name="fullName"
          autoComplete="name"
          defaultValue={state?.values?.fullName ?? fullName}
          aria-invalid={errors.fullName ? true : undefined}
          aria-describedby={errors.fullName ? "fullName-error" : undefined}
          className={inputClass(errors.fullName)}
        />
      </Field>
      <Field label="Email" name="email" error={errors.email} hint="You log in with this email.">
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          value={emailInput}
          onChange={(e) => setEmailInput(e.target.value)}
          aria-invalid={errors.email ? true : undefined}
          aria-describedby={errors.email ? "email-error" : "email-hint"}
          className={inputClass(errors.email)}
        />
      </Field>
      {emailChanged && (
        <Field
          label="Current password"
          name="currentPassword"
          error={errors.currentPassword}
          hint="Needed to change the email you log in with."
        >
          <PasswordInput
            id="currentPassword"
            name="currentPassword"
            autoComplete="current-password"
            aria-invalid={errors.currentPassword ? true : undefined}
            aria-describedby={errors.currentPassword ? "currentPassword-error" : "currentPassword-hint"}
            className={inputClass(errors.currentPassword)}
          />
        </Field>
      )}
      <Status state={state} />
      <SaveButton pending={pending} label="Save profile" pendingLabel="Saving…" />
    </form>
  );
}

export function PasswordForm() {
  const formRef = useRef<HTMLFormElement>(null);
  const [state, action, pending] = useActionState<AccountFormState, FormData>(async (previous, formData) => {
    const result = await changePassword(previous, formData);
    if (result?.saved) formRef.current?.reset();
    return result;
  }, undefined);
  const errors = state?.errors ?? {};
  const field = (name: string, label: string, autoComplete: string, hint?: string) => (
    <Field label={label} name={name} error={errors[name]} hint={hint}>
      <PasswordInput
        id={name}
        name={name}
        autoComplete={autoComplete}
        aria-invalid={errors[name] ? true : undefined}
        aria-describedby={errors[name] ? `${name}-error` : hint ? `${name}-hint` : undefined}
        className={inputClass(errors[name])}
      />
    </Field>
  );

  return (
    <form ref={formRef} action={action} noValidate className="flex flex-col gap-5">
      {field("currentPassword", "Current password", "current-password")}
      {field("newPassword", "New password", "new-password", "At least 8 characters.")}
      {field("confirmPassword", "Confirm new password", "new-password")}
      <Status state={state} />
      <SaveButton pending={pending} label="Change password" pendingLabel="Changing…" />
    </form>
  );
}

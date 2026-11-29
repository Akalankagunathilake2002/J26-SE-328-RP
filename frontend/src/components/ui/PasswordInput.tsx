"use client";

import { useState, type InputHTMLAttributes } from "react";
import { Eye, EyeOff } from "lucide-react";

type PasswordInputProps = Omit<InputHTMLAttributes<HTMLInputElement>, "type"> & {
  /** Start with the password visible (e.g. a password an admin is setting for someone else) */
  defaultVisible?: boolean;
};

/**
 * A password field with a show/hide button. Takes the same props as <input>; `className` styles the input
 * itself (it gets extra right padding for the button). The button never submits the form.
 */
export function PasswordInput({ className = "", defaultVisible = false, id, disabled, ...props }: PasswordInputProps) {
  const [visible, setVisible] = useState(defaultVisible);
  return (
    <span className="relative block w-full">
      <input {...props} id={id} disabled={disabled} type={visible ? "text" : "password"} className={`${className} w-full pr-12`} />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        disabled={disabled}
        aria-label={visible ? "Hide password" : "Show password"}
        aria-pressed={visible}
        aria-controls={id}
        title={visible ? "Hide password" : "Show password"}
        className="absolute inset-y-0 right-1.5 my-auto grid size-9 place-items-center rounded-lg text-[#5a5663] transition-colors hover:bg-[#f1ede4] hover:text-[#1d1b24] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#6d4aff]/20 disabled:opacity-50"
      >
        {visible ? <EyeOff className="size-[18px]" aria-hidden="true" /> : <Eye className="size-[18px]" aria-hidden="true" />}
      </button>
    </span>
  );
}

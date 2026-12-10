// Shared visual tokens for the Skillaro Admin Control Centre, aligned with the homepage Fraunces + Figtree aesthetic.

export const ADMIN_TOKENS = {
  surface: {
    page: "bg-[#f4f2ee]",
    card: "bg-white",
    subtle: "bg-[#faf8f5]",
    muted: "bg-[#f7f5f1]",
    violetTint: "bg-[#f7f5ff]",
    violetSoft: "bg-[#efe8ff]",
  },
  border: {
    card: "border-[#e4dfd5]",
    divider: "border-[#efebe3]",
    input: "border-[#ddd7cb]",
    violet: "border-[#ddd2ff]",
    violetStrong: "border-[#c9b8ff]",
  },
  text: {
    primary: "text-[#141413]",
    heading: "text-[#1d1b24]",
    secondary: "text-[#5a5663]",
    muted: "text-[#8a877f]",
    violet: "text-[#4a2fd0]",
    violetStrong: "text-[#3d24b8]",
  },
  radius: {
    card: "rounded-[18px]",
    control: "rounded-[12px]",
    badge: "rounded-full",
  },
  shadow: {
    card: "shadow-[0_1px_3px_rgba(40,30,10,0.04)]",
    elevated: "shadow-[0_14px_34px_-20px_rgba(40,30,10,0.28)]",
    primaryButton: "shadow-[0_8px_20px_-10px_rgba(91,61,245,0.75)]",
  },
  typography: {
    editorialHeading: "font-editorial font-semibold tracking-[-0.015em] text-[#141413]",
    sectionHeading: "font-editorial font-semibold tracking-[-0.01em] text-[#141413]",
    eyebrow: "text-[11px] font-bold uppercase tracking-[0.12em] text-[#5b3df5]",
  },
} as const;

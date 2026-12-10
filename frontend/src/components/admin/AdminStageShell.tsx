import Link from "next/link";
import { ArrowRight, Layers } from "lucide-react";

import {
  EmptyState,
  PageHeader,
  StatusBadge,
  buttonClasses,
  type BreadcrumbItem,
} from "@/components/admin/ui";

export interface AdminStageShellProps {
  section: string;
  title: string;
  description: string;
  breadcrumbs: BreadcrumbItem[];
  stageNote: string;
  primaryHref?: string;
  primaryLabel?: string;
}

/** Lightweight Stage-1 route shell ensuring every navigation target resolves cleanly without mock data. */
export function AdminStageShell({
  section,
  title,
  description,
  breadcrumbs,
  stageNote,
  primaryHref,
  primaryLabel,
}: AdminStageShellProps) {
  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={breadcrumbs}
        eyebrow={section}
        title={title}
        description={description}
        actions={
          <StatusBadge tone="violet" label="Control Centre Shell" dot size="md" />
        }
      />

      <EmptyState
        icon={<Layers className="size-5" aria-hidden="true" />}
        title={`${title} workspace ready for integration`}
        description={stageNote}
        action={
          primaryHref && primaryLabel ? (
            <Link
              href={primaryHref}
              className={buttonClasses({ variant: "secondary", size: "md" })}
            >
              <span>{primaryLabel}</span>
              <ArrowRight className="size-4" aria-hidden="true" />
            </Link>
          ) : undefined
        }
      />
    </div>
  );
}

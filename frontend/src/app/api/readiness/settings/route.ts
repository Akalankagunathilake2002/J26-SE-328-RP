import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardReadinessSettingsGet } from "@/lib/readinessSettingsProxy";

export async function GET(): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return forwardReadinessSettingsGet({ token });
}

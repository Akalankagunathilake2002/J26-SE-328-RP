import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardReadinessSettingSnapshotGet } from "@/lib/readinessSettingsProxy";

export async function GET(
  _request: Request,
  ctx: { params: Promise<{ configVersion: string }> },
): Promise<Response> {
  const { configVersion } = await ctx.params;
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return forwardReadinessSettingSnapshotGet(configVersion, { token });
}

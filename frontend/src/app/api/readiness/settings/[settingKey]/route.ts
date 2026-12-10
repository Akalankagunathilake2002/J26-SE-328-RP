import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardReadinessSettingUpdate } from "@/lib/readinessSettingsProxy";

export async function PUT(
  request: Request,
  ctx: { params: Promise<{ settingKey: string }> },
): Promise<Response> {
  const { settingKey } = await ctx.params;
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return forwardReadinessSettingUpdate(request, settingKey, { token });
}

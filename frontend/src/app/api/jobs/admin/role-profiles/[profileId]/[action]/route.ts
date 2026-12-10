import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardC01ProfilePublicationRequest } from "@/lib/jobsAdminProxy";

export async function POST(
  _request: Request,
  context: { params: Promise<{ profileId: string; action: string }> },
): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  const { profileId, action } = await context.params;
  return forwardC01ProfilePublicationRequest({ token, profileId, action });
}


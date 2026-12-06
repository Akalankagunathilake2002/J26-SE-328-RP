import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardReadinessSyncRequest } from "@/lib/readinessSyncProxy";

export async function POST(): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return forwardReadinessSyncRequest({ token });
}

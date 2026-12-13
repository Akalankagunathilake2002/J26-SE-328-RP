import { cookies } from "next/headers";

import { getUser, SESSION_COOKIE } from "@/lib/auth";
import { forwardStudentC02Request } from "@/lib/studentProxy";

export async function GET(): Promise<Response> {
  const [cookieStore, user] = await Promise.all([cookies(), getUser()]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  return forwardStudentC02Request("GET", "", { token, userId: user?.id });
}

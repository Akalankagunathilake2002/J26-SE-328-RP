import { cookies } from "next/headers";

import { getCurrentUser, SESSION_COOKIE } from "@/lib/auth";
import { forwardStudentC02Request } from "@/lib/studentProxy";

export async function GET(): Promise<Response> {
  const [cookieStore, user] = await Promise.all([cookies(), getCurrentUser()]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  return forwardStudentC02Request("GET", "/proficiency", { token, userId: user?.id });
}

export async function PUT(request: Request): Promise<Response> {
  const [cookieStore, user] = await Promise.all([cookies(), getCurrentUser()]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  const rawBody = await request.text();
  return forwardStudentC02Request("PUT", "/proficiency", { token, userId: user?.id }, rawBody);
}

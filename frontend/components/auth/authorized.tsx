import { getSession } from "@/lib/auth/server";
import { can } from "@/lib/auth/policy";
import { AccessRestricted } from "./restricted";

/** Server-side page gate; IAM separately authorizes every API read and mutation. */
export async function Authorized({
  permission,
  children,
}: {
  permission: string;
  children: React.ReactNode;
}) {
  const session = await getSession();
  if (!session || !can(session, permission))
    return <AccessRestricted permissions={session?.permissions ?? []} />;
  return <>{children}</>;
}

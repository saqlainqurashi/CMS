import type { Metadata } from "next";
import { AuditPage } from "@/features/policy-strategy/audit-page";

export const metadata: Metadata = { title: "Audit & history" };
export default function Page() {
  return <AuditPage />;
}

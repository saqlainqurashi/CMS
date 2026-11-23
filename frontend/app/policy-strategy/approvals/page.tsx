import type { Metadata } from "next";
import { ApprovalsPage } from "@/features/policy-strategy/approvals-page";

export const metadata: Metadata = { title: "Approvals" };
export default function Page() {
  return <ApprovalsPage />;
}

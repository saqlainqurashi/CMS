import type { Metadata } from "next";
import { ApprovalsPage } from "@/features/supervisor/approvals-page";

export const metadata: Metadata = { title: "Exception approvals" };

export default function Page() {
  return <ApprovalsPage />;
}

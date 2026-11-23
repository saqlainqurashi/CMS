import type { Metadata } from "next";
import { HistoryPage } from "@/features/policy-approver/history-page";

export const metadata: Metadata = { title: "Decision history" };

export default function Page() {
  return <HistoryPage />;
}

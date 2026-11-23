import type { Metadata } from "next";
import { RecoveryTrendsPage } from "@/features/executive/recovery-page";

export const metadata: Metadata = { title: "Recovery trends" };

export default function Page() {
  return <RecoveryTrendsPage />;
}

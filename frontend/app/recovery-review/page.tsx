import type { Metadata } from "next";
import { RecoveryOverview } from "@/features/recovery-review/overview";

export const metadata: Metadata = { title: "Overview" };
export default function Page() {
  return <RecoveryOverview />;
}

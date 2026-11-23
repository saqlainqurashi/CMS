import type { Metadata } from "next";
import { PerformancePage } from "@/features/supervisor/performance-page";

export const metadata: Metadata = { title: "Team performance" };

export default function Page() {
  return <PerformancePage />;
}

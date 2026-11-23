import type { Metadata } from "next";
import { WorkloadPage } from "@/features/supervisor/workload-page";

export const metadata: Metadata = { title: "Workload & assignment" };

export default function Page() {
  return <WorkloadPage />;
}

import type { Metadata } from "next";
import { ReportsPage } from "@/features/executive/reports-page";

export const metadata: Metadata = { title: "Management reports" };

export default function Page() {
  return <ReportsPage />;
}

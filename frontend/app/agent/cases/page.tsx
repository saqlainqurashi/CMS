import type { Metadata } from "next";
import { CasesPage } from "@/features/agent/cases-page";

export const metadata: Metadata = { title: "My cases" };

export default function Page() {
  return <CasesPage />;
}

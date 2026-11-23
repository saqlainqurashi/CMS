import type { Metadata } from "next";
import { EscalationsPage } from "@/features/supervisor/escalations-page";

export const metadata: Metadata = { title: "Escalations" };

export default function Page() {
  return <EscalationsPage />;
}

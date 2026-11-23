import type { Metadata } from "next";
import { LegalPage } from "@/features/recovery/legal-page";

export const metadata: Metadata = { title: "Legal proceedings" };

export default function Page() {
  return <LegalPage />;
}

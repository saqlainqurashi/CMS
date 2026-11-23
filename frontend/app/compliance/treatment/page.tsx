import type { Metadata } from "next";
import { TreatmentPage } from "@/features/compliance/treatment-page";

export const metadata: Metadata = { title: "Customer treatment" };

export default function Page() {
  return <TreatmentPage />;
}

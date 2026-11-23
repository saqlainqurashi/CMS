import type { Metadata } from "next";
import { PlansPage } from "@/features/hardship/plans-page";

export const metadata: Metadata = { title: "Restructuring plans" };

export default function Page() {
  return <PlansPage />;
}

import type { Metadata } from "next";
import { PoliciesPage } from "@/features/compliance/policies-page";

export const metadata: Metadata = { title: "Policy compliance" };

export default function Page() {
  return <PoliciesPage />;
}

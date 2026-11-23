import type { Metadata } from "next";
import { PoliciesPage } from "@/features/policy-admin/policies-page";

export const metadata: Metadata = { title: "Policies" };

export default function Page() {
  return <PoliciesPage />;
}

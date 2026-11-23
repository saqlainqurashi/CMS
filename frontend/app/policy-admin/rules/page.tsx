import type { Metadata } from "next";
import { RulesPage } from "@/features/policy-admin/rules-page";

export const metadata: Metadata = { title: "Rule library" };

export default function Page() {
  return <RulesPage />;
}

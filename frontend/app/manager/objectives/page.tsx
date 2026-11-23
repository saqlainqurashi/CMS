import type { Metadata } from "next";
import { ObjectivesPage } from "@/features/manager/objectives-page";

export const metadata: Metadata = { title: "Operational objectives" };

export default function Page() {
  return <ObjectivesPage />;
}

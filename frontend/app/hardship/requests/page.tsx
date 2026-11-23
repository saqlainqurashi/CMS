import type { Metadata } from "next";
import { RequestsPage } from "@/features/hardship/requests-page";

export const metadata: Metadata = { title: "Hardship requests" };

export default function Page() {
  return <RequestsPage />;
}

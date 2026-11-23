import type { Metadata } from "next";
import { AgenciesPage } from "@/features/recovery/agencies-page";

export const metadata: Metadata = { title: "Recovery agencies" };

export default function Page() {
  return <AgenciesPage />;
}

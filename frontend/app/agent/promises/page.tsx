import type { Metadata } from "next";
import { PromisesPage } from "@/features/agent/promises-page";

export const metadata: Metadata = { title: "Promises to pay" };

export default function Page() {
  return <PromisesPage />;
}

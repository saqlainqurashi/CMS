import type { Metadata } from "next";
import { DelinquencyPage } from "@/features/executive/delinquency-page";

export const metadata: Metadata = { title: "Delinquency distribution" };

export default function Page() {
  return <DelinquencyPage />;
}

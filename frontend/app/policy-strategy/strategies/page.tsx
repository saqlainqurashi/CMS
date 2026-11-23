import type { Metadata } from "next";
import { StrategiesPage } from "@/features/policy-strategy/strategies-page";

export const metadata: Metadata = { title: "Strategies" };
export default function Page() {
  return <StrategiesPage />;
}

import type { Metadata } from "next";
import { Simulator } from "@/features/policy-strategy/simulator";

export const metadata: Metadata = { title: "Strategy simulator" };
export default function Page() {
  return <Simulator />;
}

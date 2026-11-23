import type { Metadata } from "next";
import { ActivityPage } from "@/features/compliance/activity-page";

export const metadata: Metadata = { title: "Activity review" };

export default function Page() {
  return <ActivityPage />;
}

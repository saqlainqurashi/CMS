import type { Metadata } from "next";
import { WorkQueue } from "@/features/collections/work-queue";

export const metadata: Metadata = { title: "Case work queues" };

export default function Page() {
  return <WorkQueue />;
}

import type { Metadata } from "next";
import { TasksPage } from "@/features/agent/tasks-page";

export const metadata: Metadata = { title: "Tasks & follow-ups" };

export default function Page() {
  return <TasksPage />;
}

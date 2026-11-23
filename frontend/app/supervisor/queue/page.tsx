import { IncomingQueue } from "@/features/supervisor/incoming-queue";

export const metadata = { title: "Incoming cases" };

export default function Page() {
  return <IncomingQueue />;
}

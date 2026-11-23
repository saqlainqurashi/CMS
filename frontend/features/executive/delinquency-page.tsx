"use client";
import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DelinquencyDashboard } from "@/features/delinquency/views";
export function DelinquencyPage() {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <DelinquencyDashboard />
    </QueryClientProvider>
  );
}

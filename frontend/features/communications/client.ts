import { ApiError } from "@/lib/api/error";
export async function commRequest<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch(`/api/communications/${path}`, {
    method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(20000),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(
      response.status,
      data?.message ?? "Communications request failed",
    );
  return data;
}
export interface Communication {
  id: string;
  case_id: string;
  customer_ref: string;
  channel: string;
  template_code: string;
  status: string;
  scheduled_at: string;
  submitted_at: string | null;
  delivered_at: string | null;
  failure_code: string | null;
  simulated: boolean;
  attempt_count: number;
}
export interface TemplateVersion {
  id: string;
  version: number;
  status: string;
  body: string;
  html_body: string;
  subject: string;
  allowed_variables: string[];
  created_by: string;
  approved_by: string | null;
}
export interface Template {
  id: string;
  code: string;
  name: string;
  purpose: string;
  channel: string;
  current_version: number;
  versions: TemplateVersion[];
}
export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

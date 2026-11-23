import { NextRequest } from "next/server";
import { proxy, INTEGRATION } from "@/lib/simulator/proxy";

type Ctx = { params: Promise<{ path: string[] }> };
const handle = async (request: NextRequest, { params }: Ctx) =>
  proxy(request, (await params).path, INTEGRATION);

export { handle as GET, handle as POST };

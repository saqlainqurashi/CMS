import { NextRequest } from "next/server";
import { proxy, SIMULATOR } from "@/lib/simulator/proxy";

type Ctx = { params: Promise<{ path: string[] }> };
const handle = async (request: NextRequest, { params }: Ctx) =>
  proxy(request, (await params).path, SIMULATOR);

export { handle as GET, handle as POST, handle as PATCH, handle as DELETE };

/**
 * CopilotKit Runtime server.
 * Translates CopilotKit's GraphQL protocol <-> AG-UI SSE protocol.
 */

import {
  CopilotRuntime,
  ExperimentalEmptyAdapter,
  copilotRuntimeNodeHttpEndpoint,
} from "@copilotkit/runtime";
import { HttpAgent } from "@ag-ui/client";
import http from "http";

const AGENT_URL = process.env.AGENT_URL || "http://localhost:8081";
const BEARER_TOKEN = process.env.BEARER_TOKEN || "";
const PORT = parseInt(process.env.COPILOTKIT_PORT || "4000");

const agentHeaders: Record<string, string> = {};
if (BEARER_TOKEN) {
  agentHeaders["Authorization"] = `Bearer ${BEARER_TOKEN}`;
}

const runtime = new CopilotRuntime({
  agents: {
    default: new HttpAgent({
      url: AGENT_URL,
      headers: agentHeaders,
      // AgentCore cold starts can take 15-30s
      timeout: 120000,
    }),
  },
});

const handler = copilotRuntimeNodeHttpEndpoint({
  runtime,
  serviceAdapter: new ExperimentalEmptyAdapter(),
  endpoint: "/api/copilotkit",
});

const server = http.createServer((req, res) => {
  // CORS
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type, Authorization");

  if (req.method === "OPTIONS") {
    res.writeHead(204);
    res.end();
    return;
  }

  return handler(req, res);
});

server.listen(PORT, () => {
  console.log(`[CopilotKit Runtime] http://localhost:${PORT}/api/copilotkit`);
  console.log(`[CopilotKit Runtime] AG-UI Agent: ${AGENT_URL}`);
});

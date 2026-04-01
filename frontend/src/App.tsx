import { CopilotKit } from "@copilotkit/react-core";
import { CopilotSidebar } from "@copilotkit/react-ui";
import { useCopilotAction } from "@copilotkit/react-core";
import "@copilotkit/react-ui/styles.css";
import MessageFlow from "./components/MessageFlow";

const COPILOTKIT_URL =
  import.meta.env.VITE_COPILOTKIT_URL || "http://localhost:4000/api/copilotkit";

function FinanceTools() {
  useCopilotAction({
    name: "add_expense",
    description: "Add a new expense transaction",
    available: "disabled",
    parameters: [
      { name: "user_alias", type: "string", required: true },
      { name: "amount", type: "number", required: true },
      { name: "description", type: "string", required: true },
      { name: "category", type: "string", required: false },
    ],
    render: ({ args, status }) => (
      <div style={cardStyle}>
        <div style={cardHeaderStyle}>
          {status === "executing" ? "Adding Expense..." : "Expense Added"}
        </div>
        <div style={cardBodyStyle}>
          <div style={amountStyle}>-${args.amount?.toFixed(2) ?? "0.00"}</div>
          <div>{args.description ?? ""}</div>
          <span style={categoryBadgeStyle}>{args.category ?? "other"}</span>
        </div>
      </div>
    ),
  });

  useCopilotAction({
    name: "interactive_add_expense",
    description: "Add expense interactively with MCP Elicitation",
    available: "disabled",
    parameters: [{ name: "user_alias", type: "string", required: true }],
    render: ({ status }) => (
      <div style={{ ...cardStyle, borderLeft: "4px solid #f59e0b" }}>
        <div style={cardHeaderStyle}>
          {status === "executing"
            ? "MCP Elicitation in Progress..."
            : "Interactive Expense Added (via Elicitation)"}
        </div>
        {status === "executing" && (
          <div style={elicitationBadgeStyle}>
            MCP server is collecting details step-by-step. Respond in the Message Flow panel.
          </div>
        )}
      </div>
    ),
  });

  useCopilotAction({
    name: "interactive_add_income",
    description: "Add income interactively with MCP Elicitation",
    available: "disabled",
    parameters: [{ name: "user_alias", type: "string", required: true }],
    render: ({ status }) => (
      <div style={{ ...cardStyle, borderLeft: "4px solid #10b981" }}>
        <div style={cardHeaderStyle}>
          {status === "executing"
            ? "MCP Elicitation in Progress..."
            : "Interactive Income Added (via Elicitation)"}
        </div>
        {status === "executing" && (
          <div style={{ ...elicitationBadgeStyle, background: "#d1fae5", color: "#065f46" }}>
            MCP server is collecting details step-by-step. Respond in the Message Flow panel.
          </div>
        )}
      </div>
    ),
  });

  useCopilotAction({
    name: "analyze_spending",
    description: "AI-powered spending analysis via MCP Sampling",
    available: "disabled",
    parameters: [{ name: "user_alias", type: "string", required: true }],
    render: ({ status }) => (
      <div style={{ ...cardStyle, borderLeft: "4px solid #8b5cf6" }}>
        <div style={cardHeaderStyle}>
          {status === "executing"
            ? "Analyzing via MCP Sampling..."
            : "Spending Analysis Complete"}
        </div>
        {status === "executing" && (
          <div style={samplingBadgeStyle}>
            Server delegated LLM inference to client (Sampling)
          </div>
        )}
      </div>
    ),
  });

  useCopilotAction({
    name: "get_balance",
    description: "Get account balance",
    available: "disabled",
    parameters: [{ name: "user_alias", type: "string", required: true }],
    render: ({ status }) => (
      <div style={{ ...cardStyle, borderLeft: "4px solid #10b981" }}>
        <div style={cardHeaderStyle}>
          {status === "executing" ? "Checking Balance..." : "Balance Retrieved"}
        </div>
      </div>
    ),
  });

  return null;
}

export default function App() {
  return (
    <div style={appContainerStyle}>
      <CopilotKit runtimeUrl={COPILOTKIT_URL}>
        <FinanceTools />
        {/* Left: main content with architecture diagram */}
        <div style={mainContentStyle}>
          <header style={headerStyle}>
            <h1 style={titleStyle}>Smart Finance Assistant</h1>
            <p style={subtitleStyle}>
              AG-UI + MCP Elicitation & Sampling Demo on AgentCore
            </p>
          </header>
          <ArchitectureDiagram />
          <div style={quickStartStyle}>
            <h3 style={{ margin: "0 0 8px 0", fontSize: "14px" }}>
              Quick Start Commands:
            </h3>
            <code style={codeStyle}>Add an expense interactively</code>
            <code style={codeStyle}>Add income interactively</code>
            <code style={codeStyle}>Analyze my spending</code>
            <code style={codeStyle}>Add $50 for groceries</code>
            <code style={codeStyle}>Add $300 salary</code>
            <code style={codeStyle}>Show my balance</code>
          </div>
        </div>
        {/* Right: Message Flow + Chat Sidebar */}
        <MessageFlow />
        <CopilotSidebar
          clickOutsideToClose={false}
          defaultOpen={true}
          labels={{
            title: "Finance Assistant",
            initial:
              "Hi! I'm your Smart Finance Assistant.\n\nTry saying:\n- 'Add an expense interactively' (MCP Elicitation)\n- 'Add income interactively' (MCP Elicitation)\n- 'Analyze my spending' (MCP Sampling)\n- 'Add $50 for groceries'\n- 'Show my balance'",
          }}
        />
      </CopilotKit>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Architecture Diagram (SVG)
// ---------------------------------------------------------------------------

function ArchitectureDiagram() {
  const W = 620;
  const H = 380;

  // Box definitions
  const boxes = [
    { id: "frontend", x: 30, y: 20, w: 130, h: 50, label: "Chatbot", sublabel: "Frontend", color: "#3b82f6", bg: "#eff6ff" },
    { id: "copilotkit", x: 30, y: 110, w: 130, h: 50, label: "CopilotKit", sublabel: "Runtime", color: "#6366f1", bg: "#eef2ff" },
    { id: "agent", x: 230, y: 110, w: 140, h: 50, label: "AG-UI Agent", sublabel: "Strands + MCP Client", color: "#f59e0b", bg: "#fffbeb" },
    { id: "mcp", x: 450, y: 110, w: 140, h: 50, label: "MCP Server", sublabel: "FastMCP", color: "#10b981", bg: "#ecfdf5" },
    { id: "bedrock", x: 230, y: 240, w: 140, h: 50, label: "Amazon", sublabel: "Bedrock LLM", color: "#8b5cf6", bg: "#f5f3ff" },
    { id: "dynamo", x: 450, y: 240, w: 140, h: 50, label: "Amazon", sublabel: "DynamoDB", color: "#ef4444", bg: "#fef2f2" },
  ];

  // Connection definitions: [fromId, toId, label, color, dashed?]
  type Conn = [string, string, string, string, boolean?];
  const connections: Conn[] = [
    ["frontend", "copilotkit", "GraphQL", "#6366f1"],
    ["copilotkit", "agent", "AG-UI SSE", "#f59e0b"],
    ["agent", "mcp", "MCP (HTTP+SSE)", "#10b981"],
    ["agent", "bedrock", "Sampling", "#8b5cf6", true],
    ["mcp", "bedrock", "", "#8b5cf6", true],  // indirect via agent
    ["mcp", "dynamo", "Read/Write", "#ef4444"],
    ["mcp", "agent", "Elicitation", "#f59e0b", true],
  ];

  const getBox = (id: string) => boxes.find((b) => b.id === id)!;

  return (
    <div style={diagramContainerStyle}>
      <svg width="100%" viewBox={`0 0 ${W} ${H}`} style={{ display: "block" }}>
        <defs>
          <marker id="arrow-blue" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#3b82f6" />
          </marker>
          <marker id="arrow-indigo" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#6366f1" />
          </marker>
          <marker id="arrow-amber" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#f59e0b" />
          </marker>
          <marker id="arrow-green" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#10b981" />
          </marker>
          <marker id="arrow-purple" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#8b5cf6" />
          </marker>
          <marker id="arrow-red" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">
            <polygon points="0 0, 8 3, 0 6" fill="#ef4444" />
          </marker>
        </defs>

        {/* Boxes */}
        {boxes.map((b) => (
          <g key={b.id}>
            <rect x={b.x} y={b.y} width={b.w} height={b.h} rx={8} fill={b.bg} stroke={b.color} strokeWidth={2} />
            <text x={b.x + b.w / 2} y={b.y + 20} textAnchor="middle" fontSize={12} fontWeight={700} fill={b.color}>
              {b.label}
            </text>
            <text x={b.x + b.w / 2} y={b.y + 36} textAnchor="middle" fontSize={10} fill="#6b7280">
              {b.sublabel}
            </text>
          </g>
        ))}

        {/* Connection: Frontend -> CopilotKit (vertical) */}
        <line x1={95} y1={70} x2={95} y2={110} stroke="#6366f1" strokeWidth={2} markerEnd="url(#arrow-indigo)" />
        <text x={102} y={95} fontSize={9} fill="#6366f1">GraphQL</text>

        {/* Connection: CopilotKit -> Agent (horizontal) */}
        <line x1={160} y1={135} x2={230} y2={135} stroke="#f59e0b" strokeWidth={2} markerEnd="url(#arrow-amber)" />
        <text x={170} y={128} fontSize={9} fill="#f59e0b">AG-UI SSE</text>

        {/* Connection: Agent -> MCP Server (horizontal) */}
        <line x1={370} y1={128} x2={450} y2={128} stroke="#10b981" strokeWidth={2} markerEnd="url(#arrow-green)" />
        <text x={380} y={122} fontSize={9} fill="#10b981">MCP (HTTP)</text>

        {/* Connection: MCP Server -> Agent (Elicitation, dashed, below) */}
        <line x1={450} y1={145} x2={370} y2={145} stroke="#f59e0b" strokeWidth={2} strokeDasharray="5,3" markerEnd="url(#arrow-amber)" />
        <text x={385} y={158} fontSize={9} fill="#f59e0b">ctx.elicit()</text>

        {/* Connection: Agent -> Bedrock (vertical) */}
        <line x1={280} y1={160} x2={280} y2={240} stroke="#8b5cf6" strokeWidth={2} markerEnd="url(#arrow-purple)" />
        <text x={286} y={205} fontSize={9} fill="#8b5cf6">Invoke Model</text>

        {/* Connection: MCP -> Agent (Sampling request, curved) */}
        <path d="M 490,160 Q 490,200 370,200 Q 330,200 320,185" fill="none" stroke="#8b5cf6" strokeWidth={2} strokeDasharray="5,3" markerEnd="url(#arrow-purple)" />
        <text x={400} y={195} fontSize={9} fill="#8b5cf6">ctx.sample()</text>

        {/* Connection: MCP -> DynamoDB (vertical) */}
        <line x1={520} y1={160} x2={520} y2={240} stroke="#ef4444" strokeWidth={2} markerEnd="url(#arrow-red)" />
        <text x={526} y={205} fontSize={9} fill="#ef4444">Read/Write</text>

        {/* Legend */}
        <g transform="translate(30, 310)">
          <text x={0} y={0} fontSize={11} fontWeight={700} fill="#374151">Protocol Legend:</text>
          {/* Solid line */}
          <line x1={0} y1={16} x2={30} y2={16} stroke="#6b7280" strokeWidth={2} />
          <text x={36} y={20} fontSize={10} fill="#6b7280">Direct call</text>
          {/* Dashed line */}
          <line x1={130} y1={16} x2={160} y2={16} stroke="#6b7280" strokeWidth={2} strokeDasharray="5,3" />
          <text x={166} y={20} fontSize={10} fill="#6b7280">MCP Elicitation / Sampling (server-initiated)</text>
        </g>

        {/* AgentCore Runtime boundary */}
        <rect x={215} y={95} rx={12} width={390} height={210} fill="none" stroke="#9ca3af" strokeWidth={1} strokeDasharray="8,4" />
        <text x={225} y={90} fontSize={10} fill="#9ca3af" fontWeight={600}>Amazon Bedrock AgentCore Runtime</text>
      </svg>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const appContainerStyle: React.CSSProperties = {
  display: "flex",
  height: "100vh",
  fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
  background: "#f9fafb",
};

const mainContentStyle: React.CSSProperties = {
  position: "fixed",
  top: 0,
  left: 0,
  right: 788, // 340px MessageFlow + 448px CopilotKit sidebar (28rem)
  bottom: 0,
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  justifyContent: "center",
  padding: "24px",
  overflow: "auto",
};

const headerStyle: React.CSSProperties = {
  textAlign: "center",
  marginBottom: "16px",
};

const titleStyle: React.CSSProperties = {
  fontSize: "24px",
  fontWeight: 700,
  color: "#111827",
  margin: "0 0 4px 0",
};

const subtitleStyle: React.CSSProperties = {
  fontSize: "13px",
  color: "#6b7280",
  margin: 0,
};

const diagramContainerStyle: React.CSSProperties = {
  background: "white",
  borderRadius: "12px",
  padding: "16px",
  boxShadow: "0 1px 3px rgba(0,0,0,0.1)",
  marginBottom: "16px",
  width: "100%",
};

const quickStartStyle: React.CSSProperties = {
  background: "white",
  borderRadius: "8px",
  padding: "16px",
  textAlign: "left",
  boxShadow: "0 1px 3px rgba(0,0,0,0.1)",
  width: "100%",
};

const codeStyle: React.CSSProperties = {
  display: "block",
  background: "#f3f4f6",
  padding: "5px 10px",
  borderRadius: "4px",
  fontSize: "12px",
  marginBottom: "3px",
  color: "#374151",
};

const cardStyle: React.CSSProperties = {
  background: "white",
  borderRadius: "8px",
  padding: "12px 16px",
  margin: "8px 0",
  boxShadow: "0 1px 3px rgba(0,0,0,0.1)",
  borderLeft: "4px solid #3b82f6",
};

const cardHeaderStyle: React.CSSProperties = {
  fontSize: "12px",
  fontWeight: 600,
  color: "#6b7280",
  marginBottom: "8px",
  textTransform: "uppercase" as const,
  letterSpacing: "0.5px",
};

const cardBodyStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "12px",
};

const amountStyle: React.CSSProperties = {
  fontSize: "20px",
  fontWeight: 700,
  color: "#ef4444",
};

const categoryBadgeStyle: React.CSSProperties = {
  background: "#e5e7eb",
  borderRadius: "12px",
  padding: "2px 10px",
  fontSize: "11px",
  color: "#4b5563",
};

const elicitationBadgeStyle: React.CSSProperties = {
  marginTop: "8px",
  padding: "6px 10px",
  background: "#fef3c7",
  borderRadius: "4px",
  fontSize: "11px",
  color: "#92400e",
};

const samplingBadgeStyle: React.CSSProperties = {
  marginTop: "8px",
  padding: "6px 10px",
  background: "#ede9fe",
  borderRadius: "4px",
  fontSize: "11px",
  color: "#5b21b6",
};

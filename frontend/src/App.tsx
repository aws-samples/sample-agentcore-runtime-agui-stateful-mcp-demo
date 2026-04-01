import { CopilotKit } from "@copilotkit/react-core";
import { CopilotSidebar } from "@copilotkit/react-ui";
import { useCopilotAction } from "@copilotkit/react-core";
import "@copilotkit/react-ui/styles.css";

/**
 * The runtime URL points to the CopilotKit Runtime (Node.js),
 * which translates GraphQL <-> AG-UI SSE to the Python agent.
 * - Local dev: CopilotKit Runtime on port 4000
 * - Deployed: set VITE_COPILOTKIT_URL to the runtime endpoint
 */
const COPILOTKIT_URL =
  import.meta.env.VITE_COPILOTKIT_URL || "http://localhost:4000/api/copilotkit";

function FinanceTools() {
  // Render expense additions as cards in the chat
  useCopilotAction({
    name: "add_expense",
    description: "Add a new expense transaction",
    available: "disabled", // backend-only tool, render result in UI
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

  // Render interactive expense flow
  useCopilotAction({
    name: "interactive_add_expense",
    description: "Add expense interactively with MCP Elicitation",
    available: "disabled",
    parameters: [
      { name: "user_alias", type: "string", required: true },
      { name: "amount", type: "number", required: true },
      { name: "description", type: "string", required: true },
      { name: "category", type: "string", required: true },
    ],
    render: ({ args, status }) => (
      <div style={{ ...cardStyle, borderLeft: "4px solid #f59e0b" }}>
        <div style={cardHeaderStyle}>
          {status === "executing"
            ? "MCP Elicitation in Progress..."
            : "Interactive Expense Added (via Elicitation)"}
        </div>
        <div style={cardBodyStyle}>
          <div style={amountStyle}>-${args.amount?.toFixed(2) ?? "0.00"}</div>
          <div>{args.description ?? ""}</div>
          <span style={categoryBadgeStyle}>{args.category ?? "other"}</span>
        </div>
        {status === "executing" && (
          <div style={elicitationBadgeStyle}>
            Server is verifying each field via elicitation...
          </div>
        )}
      </div>
    ),
  });

  // Render spending analysis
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

  // Render balance check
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
        <div style={mainContentStyle}>
          <header style={headerStyle}>
            <h1 style={titleStyle}>Smart Finance Assistant</h1>
            <p style={subtitleStyle}>
              AG-UI + MCP Elicitation & Sampling Demo on AgentCore
            </p>
            <div style={featureGridStyle}>
              <FeatureCard
                title="MCP Elicitation"
                description='Say "add expense interactively" - the MCP server asks the agent for user input step by step'
                color="#f59e0b"
              />
              <FeatureCard
                title="MCP Sampling"
                description='Say "analyze my spending" - the MCP server delegates LLM inference to the agent'
                color="#8b5cf6"
              />
              <FeatureCard
                title="AG-UI Streaming"
                description="Real-time streaming responses with tool result rendering via CopilotKit"
                color="#3b82f6"
              />
            </div>
            <div style={quickStartStyle}>
              <h3 style={{ margin: "0 0 8px 0", fontSize: "14px" }}>
                Quick Start Commands:
              </h3>
              <code style={codeStyle}>Add an expense of $25 for lunch</code>
              <code style={codeStyle}>Add an expense interactively</code>
              <code style={codeStyle}>Show my balance</code>
              <code style={codeStyle}>Analyze my spending</code>
              <code style={codeStyle}>Set a food budget of $500</code>
            </div>
          </header>
        </div>
        <CopilotSidebar
          clickOutsideToClose={false}
          defaultOpen={true}
          labels={{
            title: "Finance Assistant",
            initial:
              "Hi! I'm your Smart Finance Assistant. I can help you track expenses, manage budgets, and analyze your spending.\n\nTry saying:\n- 'Add an expense interactively' (MCP Elicitation demo)\n- 'Analyze my spending' (MCP Sampling demo)\n- 'Add $50 for groceries'\n- 'Show my balance'",
          }}
        />
      </CopilotKit>
    </div>
  );
}

function FeatureCard({
  title,
  description,
  color,
}: {
  title: string;
  description: string;
  color: string;
}) {
  return (
    <div style={{ ...featureCardStyle, borderTop: `3px solid ${color}` }}>
      <h3 style={{ margin: "0 0 4px 0", fontSize: "14px", color }}>{title}</h3>
      <p style={{ margin: 0, fontSize: "12px", color: "#6b7280" }}>
        {description}
      </p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const appContainerStyle: React.CSSProperties = {
  display: "flex",
  height: "100vh",
  fontFamily:
    '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
  background: "#f9fafb",
};

const mainContentStyle: React.CSSProperties = {
  flex: 1,
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  justifyContent: "center",
  padding: "40px",
  marginRight: "420px",
};

const headerStyle: React.CSSProperties = {
  textAlign: "center",
  maxWidth: "600px",
};

const titleStyle: React.CSSProperties = {
  fontSize: "28px",
  fontWeight: 700,
  color: "#111827",
  margin: "0 0 8px 0",
};

const subtitleStyle: React.CSSProperties = {
  fontSize: "14px",
  color: "#6b7280",
  margin: "0 0 32px 0",
};

const featureGridStyle: React.CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(3, 1fr)",
  gap: "16px",
  marginBottom: "32px",
};

const featureCardStyle: React.CSSProperties = {
  background: "white",
  borderRadius: "8px",
  padding: "16px",
  textAlign: "left",
  boxShadow: "0 1px 3px rgba(0,0,0,0.1)",
};

const quickStartStyle: React.CSSProperties = {
  background: "white",
  borderRadius: "8px",
  padding: "16px",
  textAlign: "left",
  boxShadow: "0 1px 3px rgba(0,0,0,0.1)",
};

const codeStyle: React.CSSProperties = {
  display: "block",
  background: "#f3f4f6",
  padding: "6px 10px",
  borderRadius: "4px",
  fontSize: "13px",
  marginBottom: "4px",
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

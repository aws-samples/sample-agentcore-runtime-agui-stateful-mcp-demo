import { useEffect, useRef, useState, useCallback } from "react";

/**
 * Real-time message flow panel showing Agent <-> MCP Server interactions.
 * Connects to the agent's /events SSE endpoint and renders a sequence diagram.
 *
 * For MCP Elicitation: when an elicit_req event arrives with a request_id,
 * an inline input form appears so the user can respond directly in this panel.
 */

interface MCPEvent {
  id: string;
  ts: number;
  type: string;
  source: string;
  target: string;
  label: string;
  tool: string;
  data: Record<string, unknown>;
  feature: string;
}

const LANES = ["agent", "mcp_server", "bedrock"] as const;
const LANE_LABELS: Record<string, string> = {
  agent: "AG-UI Agent",
  mcp_server: "MCP Server",
  bedrock: "Bedrock LLM",
};

const FEATURE_COLORS: Record<string, { bg: string; border: string; text: string; arrow: string }> = {
  direct: { bg: "#eff6ff", border: "#3b82f6", text: "#1e40af", arrow: "#3b82f6" },
  elicitation: { bg: "#fffbeb", border: "#f59e0b", text: "#92400e", arrow: "#f59e0b" },
  sampling: { bg: "#f5f3ff", border: "#8b5cf6", text: "#5b21b6", arrow: "#8b5cf6" },
};

const AGENT_BASE_URL =
  import.meta.env.VITE_AGENT_EVENTS_URL?.replace("/events", "") || "http://localhost:8081";
const AGENT_EVENTS_URL = `${AGENT_BASE_URL}/events`;
const ELICIT_RESPONSE_URL = `${AGENT_BASE_URL}/elicit-response`;

export default function MessageFlow() {
  const [events, setEvents] = useState<MCPEvent[]>([]);
  const [connected, setConnected] = useState(false);
  // Track which elicit request_ids have been answered
  const [answeredIds, setAnsweredIds] = useState<Set<string>>(new Set());
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let es: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout>;

    function connect() {
      es = new EventSource(AGENT_EVENTS_URL);
      es.onopen = () => setConnected(true);
      es.onmessage = (msg) => {
        try {
          const event: MCPEvent = JSON.parse(msg.data);
          setEvents((prev) => [...prev.slice(-199), event]);
        } catch { /* ignore */ }
      };
      es.onerror = () => {
        setConnected(false);
        es?.close();
        retryTimer = setTimeout(connect, 3000);
      };
    }

    connect();
    return () => { es?.close(); clearTimeout(retryTimer); };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events]);

  const handleElicitSubmit = useCallback((requestId: string, field: string, value: string) => {
    // Build the response data matching the expected Pydantic schema
    let data: Record<string, unknown>;
    if (field === "amount") {
      data = { [field]: parseFloat(value) || 0 };
    } else {
      data = { [field]: value };
    }

    fetch(ELICIT_RESPONSE_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request_id: requestId, data }),
    }).catch(console.error);

    setAnsweredIds((prev) => new Set(prev).add(requestId));
  }, []);

  const handleClear = useCallback(() => {
    setEvents([]);
    setAnsweredIds(new Set());
  }, []);

  return (
    <div style={panelStyle}>
      {/* Header */}
      <div style={headerStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <h2 style={{ margin: 0, fontSize: 14, fontWeight: 700, color: "#111827" }}>
            MCP Message Flow
          </h2>
          <span style={{ ...statusDotStyle, background: connected ? "#10b981" : "#ef4444" }} />
        </div>
        <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
          {Object.entries(FEATURE_COLORS).map(([key, c]) => (
            <span key={key} style={{ fontSize: 10, color: c.text, display: "flex", alignItems: "center", gap: 3 }}>
              <span style={{ width: 8, height: 8, borderRadius: 2, background: c.arrow, display: "inline-block" }} />
              {key}
            </span>
          ))}
        </div>
        {events.length > 0 && (
          <button onClick={handleClear} style={clearBtnStyle}>Clear</button>
        )}
      </div>

      {/* Swimlane headers */}
      <div style={laneHeaderRowStyle}>
        {LANES.map((lane) => (
          <div key={lane} style={laneHeaderStyle}>{LANE_LABELS[lane]}</div>
        ))}
      </div>

      {/* Event list */}
      <div style={eventListStyle}>
        {events.length === 0 && (
          <div style={emptyStyle}>
            Waiting for MCP interactions...
            <br />
            <span style={{ fontSize: 11, color: "#9ca3af" }}>
              Try &quot;Add an expense interactively&quot; or &quot;Analyze my spending&quot;
            </span>
          </div>
        )}
        {events.map((event) => (
          <EventRow
            key={event.id}
            event={event}
            answered={answeredIds.has(event.data.request_id as string)}
            onElicitSubmit={handleElicitSubmit}
          />
        ))}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}

function EventRow({
  event,
  answered,
  onElicitSubmit,
}: {
  event: MCPEvent;
  answered: boolean;
  onElicitSubmit: (requestId: string, field: string, value: string) => void;
}) {
  const colors = FEATURE_COLORS[event.feature] || FEATURE_COLORS.direct;
  const fromIdx = LANES.indexOf(event.source as typeof LANES[number]);
  const toIdx = LANES.indexOf(event.target as typeof LANES[number]);
  const isSelf = fromIdx === toIdx;
  const goesRight = toIdx > fromIdx;

  const laneWidth = 100 / 3;
  const startX = fromIdx * laneWidth + laneWidth / 2;
  const endX = toIdx * laneWidth + laneWidth / 2;

  const isElicitReq = event.type === "elicit_req" && event.data.request_id;

  return (
    <div style={{ ...eventRowStyle, background: colors.bg }}>
      {/* Arrow SVG */}
      <div style={arrowContainerStyle}>
        <svg width="100%" height="24" style={{ overflow: "visible" }}>
          {isSelf ? (
            <>
              <circle cx={`${startX}%`} cy="12" r="5" fill="none" stroke={colors.arrow} strokeWidth="2" />
              <circle cx={`${startX}%`} cy="12" r="2" fill={colors.arrow} />
            </>
          ) : (
            <>
              <line x1={`${startX}%`} y1="12" x2={`${endX}%`} y2="12" stroke={colors.arrow} strokeWidth="2" />
              <polygon
                points={
                  goesRight
                    ? `${endX - 1.5}%,6 ${endX}%,12 ${endX - 1.5}%,18`
                    : `${endX + 1.5}%,6 ${endX}%,12 ${endX + 1.5}%,18`
                }
                fill={colors.arrow}
              />
              <circle cx={`${startX}%`} cy="12" r="3" fill={colors.arrow} />
            </>
          )}
        </svg>
      </div>

      {/* Label */}
      <div style={{ ...labelStyle, color: colors.text }}>
        <TypeBadge type={event.type} color={colors.border} />
        <span style={{ marginLeft: 4 }}>{event.label}</span>
      </div>

      {/* Elicitation prompt + inline input */}
      {isElicitReq && (
        <ElicitInput
          requestId={event.data.request_id as string}
          field={event.data.field as string}
          message={event.data.message as string}
          answered={answered}
          onSubmit={onElicitSubmit}
        />
      )}
    </div>
  );
}

function ElicitInput({
  requestId,
  field,
  message,
  answered,
  onSubmit,
}: {
  requestId: string;
  field: string;
  message: string;
  answered: boolean;
  onSubmit: (requestId: string, field: string, value: string) => void;
}) {
  const [value, setValue] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!answered) {
      inputRef.current?.focus();
    }
  }, [answered]);

  const handleSubmit = () => {
    if (!value.trim()) return;
    onSubmit(requestId, field, value.trim());
  };

  return (
    <div style={elicitBoxStyle}>
      <div style={elicitMessageStyle}>{message}</div>
      {answered ? (
        <div style={elicitAnsweredStyle}>Answered</div>
      ) : (
        <div style={elicitInputRowStyle}>
          <input
            ref={inputRef}
            type={field === "amount" ? "number" : "text"}
            step={field === "amount" ? "0.01" : undefined}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleSubmit()}
            placeholder={`Enter ${field}...`}
            style={elicitInputStyle}
          />
          <button onClick={handleSubmit} style={elicitBtnStyle}>
            Send
          </button>
        </div>
      )}
    </div>
  );
}

function TypeBadge({ type, color }: { type: string; color: string }) {
  const labels: Record<string, string> = {
    tool_invoke: "TOOL",
    call: "CALL",
    result: "RESULT",
    elicit_req: "ELICIT",
    elicit_res: "REPLY",
    sample_req: "SAMPLE",
    sample_res: "RESPONSE",
  };
  return (
    <span style={{
      fontSize: 9,
      fontWeight: 700,
      padding: "1px 5px",
      borderRadius: 3,
      background: color,
      color: "white",
      letterSpacing: "0.5px",
      flexShrink: 0,
    }}>
      {labels[type] || type.toUpperCase()}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const panelStyle: React.CSSProperties = {
  position: "fixed",
  right: 448, // sits immediately left of CopilotKit sidebar (28rem = 448px)
  top: 0,
  width: 340,
  height: "100vh",
  display: "flex",
  flexDirection: "column",
  borderLeft: "1px solid #e5e7eb",
  borderRight: "1px solid #e5e7eb",
  background: "#ffffff",
  fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, monospace',
  zIndex: 40,
};

const headerStyle: React.CSSProperties = {
  padding: "12px 16px",
  borderBottom: "1px solid #e5e7eb",
  position: "relative",
};

const statusDotStyle: React.CSSProperties = {
  width: 8,
  height: 8,
  borderRadius: "50%",
  display: "inline-block",
};

const clearBtnStyle: React.CSSProperties = {
  position: "absolute",
  top: 12,
  right: 12,
  fontSize: 11,
  padding: "2px 8px",
  borderRadius: 4,
  border: "1px solid #d1d5db",
  background: "white",
  color: "#6b7280",
  cursor: "pointer",
};

const laneHeaderRowStyle: React.CSSProperties = {
  display: "flex",
  borderBottom: "1px solid #e5e7eb",
  background: "#f9fafb",
};

const laneHeaderStyle: React.CSSProperties = {
  flex: 1,
  textAlign: "center",
  fontSize: 10,
  fontWeight: 700,
  color: "#6b7280",
  padding: "6px 0",
  textTransform: "uppercase",
  letterSpacing: "0.5px",
};

const eventListStyle: React.CSSProperties = {
  flex: 1,
  overflowY: "auto",
  overflowX: "hidden",
};

const emptyStyle: React.CSSProperties = {
  textAlign: "center",
  color: "#9ca3af",
  fontSize: 12,
  padding: "40px 20px",
  lineHeight: 1.6,
};

const eventRowStyle: React.CSSProperties = {
  borderBottom: "1px solid #f3f4f6",
  padding: "0",
};

const arrowContainerStyle: React.CSSProperties = {
  padding: "4px 12px 0 12px",
};

const labelStyle: React.CSSProperties = {
  fontSize: 11,
  padding: "2px 12px 6px 12px",
  display: "flex",
  alignItems: "center",
  gap: 4,
  lineHeight: 1.3,
  wordBreak: "break-word",
};

// Elicitation input styles
const elicitBoxStyle: React.CSSProperties = {
  margin: "0 12px 8px 12px",
  padding: "8px 10px",
  background: "#fef3c7",
  borderRadius: 6,
  border: "1px solid #fbbf24",
};

const elicitMessageStyle: React.CSSProperties = {
  fontSize: 11,
  color: "#92400e",
  marginBottom: 6,
  lineHeight: 1.4,
};

const elicitInputRowStyle: React.CSSProperties = {
  display: "flex",
  gap: 6,
};

const elicitInputStyle: React.CSSProperties = {
  flex: 1,
  fontSize: 12,
  padding: "4px 8px",
  borderRadius: 4,
  border: "1px solid #d97706",
  outline: "none",
  background: "white",
};

const elicitBtnStyle: React.CSSProperties = {
  fontSize: 11,
  fontWeight: 600,
  padding: "4px 12px",
  borderRadius: 4,
  border: "none",
  background: "#f59e0b",
  color: "white",
  cursor: "pointer",
};

const elicitAnsweredStyle: React.CSSProperties = {
  fontSize: 10,
  color: "#059669",
  fontWeight: 600,
};

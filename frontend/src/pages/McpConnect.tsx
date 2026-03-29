import React, { useState, useMemo } from "react";
import {
  Box,
  Typography,
  Card,
  CardContent,
  Tabs,
  Tab,
  Paper,
  Chip,
  IconButton,
  Snackbar,
  Table,
  TableHead,
  TableBody,
  TableRow,
  TableCell,
  Accordion,
  AccordionSummary,
  AccordionDetails,
  Alert,
  alpha,
  useTheme,
  Tooltip,
} from "@mui/material";
import { Highlight, themes } from "prism-react-renderer";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import TerminalIcon from "@mui/icons-material/Terminal";
import DesktopWindowsIcon from "@mui/icons-material/DesktopWindows";
import CloudIcon from "@mui/icons-material/Cloud";
import CodeIcon from "@mui/icons-material/Code";
import AccountTreeIcon from "@mui/icons-material/AccountTree";
import HttpIcon from "@mui/icons-material/Http";
import BarChartIcon from "@mui/icons-material/BarChart";
import RssFeedIcon from "@mui/icons-material/RssFeed";
import CategoryIcon from "@mui/icons-material/Category";
import SearchIcon from "@mui/icons-material/Search";
import DescriptionIcon from "@mui/icons-material/Description";
import PersonIcon from "@mui/icons-material/Person";
import BookmarkIcon from "@mui/icons-material/Bookmark";

/* ------------------------------------------------------------------ */
/*  Helper components                                                  */
/* ------------------------------------------------------------------ */

function TabPanel({
  children,
  value,
  index,
}: {
  children: React.ReactNode;
  value: number;
  index: number;
}) {
  return (
    <Box role="tabpanel" hidden={value !== index} sx={{ p: 3 }}>
      {value === index && children}
    </Box>
  );
}

function detectLanguage(filename?: string, code?: string): string {
  if (filename) {
    if (filename.endsWith(".json")) return "json";
    if (filename.endsWith(".py")) return "python";
    if (filename.endsWith(".ts") || filename.endsWith(".tsx")) return "typescript";
    if (filename.endsWith(".js") || filename.endsWith(".jsx")) return "javascript";
  }
  if (code) {
    if (code.trimStart().startsWith("{")) return "json";
    if (code.includes("curl ")) return "bash";
    if (code.includes("import ") && code.includes("async")) return "python";
    if (code.trimStart().startsWith("#") || code.includes("echo ")) return "bash";
  }
  return "bash";
}

function CodeSnippet({
  code,
  filename,
  language: languageOverride,
  onCopy,
}: {
  code: string;
  filename?: string;
  language?: string;
  onCopy: (text: string) => void;
}) {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const language = languageOverride ?? detectLanguage(filename, code);

  return (
    <Paper
      elevation={0}
      sx={{
        position: "relative",
        p: 2,
        pt: filename ? 4.5 : 2,
        mt: 1,
        mb: 2,
        bgcolor: isDark ? "rgb(3, 30, 46)" : "rgb(229, 246, 253)",
        border: `1px solid ${alpha(theme.palette.info.main, 0.2)}`,
        borderRadius: 2,
        overflow: "auto",
      }}
    >
      {filename && (
        <Chip
          label={filename}
          size="small"
          variant="outlined"
          sx={{
            position: "absolute",
            top: 8,
            left: 12,
            fontFamily: "monospace",
            fontSize: 11,
            color: theme.palette.text.secondary,
            borderColor: theme.palette.divider,
          }}
        />
      )}
      <Tooltip title="Copy to clipboard">
        <IconButton
          size="small"
          onClick={() => onCopy(code)}
          sx={{
            position: "absolute",
            top: 8,
            right: 8,
            color: theme.palette.text.secondary,
            "&:hover": { color: theme.palette.text.primary },
          }}
        >
          <ContentCopyIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Highlight
        theme={isDark ? themes.nightOwl : themes.nightOwlLight}
        code={code}
        language={language}
      >
        {({ tokens, getLineProps, getTokenProps }) => (
          <Box
            component="pre"
            sx={{
              m: 0,
              fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
              fontSize: 13,
              lineHeight: 1.6,
              whiteSpace: "pre-wrap",
              wordBreak: "break-word",
              bgcolor: "transparent",
            }}
          >
            {tokens.map((line, i) => (
              <div key={i} {...getLineProps({ line })}>
                {line.map((token, key) => (
                  <span key={key} {...getTokenProps({ token })} />
                ))}
              </div>
            ))}
          </Box>
        )}
      </Highlight>
    </Paper>
  );
}

/* ------------------------------------------------------------------ */
/*  Static data                                                        */
/* ------------------------------------------------------------------ */

const TOOLS = [
  {
    name: "get_stats()",
    description:
      "Returns aggregate database statistics: total articles, portals, latest article date, and 7-day count. Call this first to orient.",
    icon: <BarChartIcon />,
  },
  {
    name: "list_portals()",
    description:
      "Lists all configured news portals with their IDs, status, and last scrape time. Use the ID to filter search_articles.",
    icon: <RssFeedIcon />,
  },
  {
    name: "list_categories()",
    description:
      "Returns all distinct article categories. Use exact values in search_articles(category=...).",
    icon: <CategoryIcon />,
  },
  {
    name: "search_articles(query?, portal_id?, category?, date_from?, date_to?, page, limit)",
    description:
      "Primary search tool. Returns headlines and summaries — never full content. Supports keyword, portal, category, and date range filters.",
    icon: <SearchIcon />,
  },
  {
    name: "get_article(article_id)",
    description:
      "Fetches a single article by ID including full text and named entities (PER, ORG, LOC). Only call for detail on a specific article.",
    icon: <DescriptionIcon />,
  },
  {
    name: "get_entity_mentions(entity_type?, limit)",
    description:
      "Returns the most frequently mentioned named entities across all articles, ordered by count. Filter by PER, ORG, or LOC.",
    icon: <PersonIcon />,
  },
  {
    name: "get_articles_by_entity(entity_text, entity_type?, page, limit, include_content?)",
    description:
      "Finds articles tagged with a specific entity by the NER pipeline. More precise than search_articles for known people, organizations, and places. Set include_content=true to get full article text inline — useful for sentiment analysis without calling get_article per item.",
    icon: <BookmarkIcon />,
  },
];

const QUERY_PATTERNS = [
  {
    question: "What's in the news today?",
    calls: 'get_stats() → search_articles(date_from="today")',
  },
  {
    question: "Latest news about Trump",
    calls: 'get_articles_by_entity("Trump", "PER")',
  },
  {
    question: "Sports news",
    calls: 'list_categories() → search_articles(category="Sport")',
  },
  {
    question: "Give me details on this article",
    calls: "get_article(id)",
  },
  {
    question: "Who is mentioned the most?",
    calls: 'get_entity_mentions(entity_type="PER")',
  },
  {
    question: "News from index.hr about politics",
    calls: 'list_portals() → search_articles(portal_id=1, category="Politika")',
  },
];

/* ------------------------------------------------------------------ */
/*  Main component                                                     */
/* ------------------------------------------------------------------ */

export default function McpConnect() {
  const [tabIndex, setTabIndex] = useState(0);
  const [snackOpen, setSnackOpen] = useState(false);
  const theme = useTheme();

  const mcpUrl = useMemo(
    () => `${window.location.origin}/mcp/sse`,
    []
  );

  const handleCopy = (text: string) => {
    navigator.clipboard.writeText(text);
    setSnackOpen(true);
  };

  /* ── Tab definitions with dynamic URL ── */

  const tabs = useMemo(
    () => [
      {
        label: "Claude Code",
        icon: <TerminalIcon />,
        description:
          "Place a .mcp.json file at the project root. Claude Code picks it up automatically when you open the directory.",
        prerequisites: null,
        blocks: [
          {
            filename: ".mcp.json",
            code: `{
  "mcpServers": {
    "coonet": {
      "type": "sse",
      "url": "${mcpUrl}"
    }
  }
}`,
          },
          {
            filename: "Verify connection",
            code: `claude mcp list
# Expected: coonet: ${mcpUrl} (SSE) - ✓ Connected`,
          },
        ],
      },
      {
        label: "Claude Desktop",
        icon: <DesktopWindowsIcon />,
        description:
          "Edit the Claude Desktop config file and restart the app. Tools appear automatically in conversations.",
        prerequisites: null,
        blocks: [
          {
            filename: "~/Library/Application Support/Claude/claude_desktop_config.json",
            code: `{
  "mcpServers": {
    "coonet": {
      "type": "sse",
      "url": "${mcpUrl}"
    }
  }
}`,
          },
        ],
      },
      {
        label: "Production / Remote",
        icon: <CloudIcon />,
        description:
          "When connecting to a remote CooNet instance, include HTTP Basic Auth credentials (the same username/password as the web UI).",
        prerequisites: null,
        blocks: [
          {
            filename: "MCP config with auth",
            code: `{
  "mcpServers": {
    "coonet": {
      "type": "sse",
      "url": "${mcpUrl}",
      "headers": {
        "Authorization": "Basic <base64(username:password)>"
      }
    }
  }
}`,
          },
          {
            filename: "Generate base64 credentials",
            code: `echo -n "username:password" | base64`,
          },
        ],
      },
      {
        label: "Python SDK",
        icon: <CodeIcon />,
        description:
          "Connect programmatically using the official MCP Python SDK. Works with any LLM — just wire the tool results into your model's function-calling interface.",
        prerequisites: "pip install mcp",
        blocks: [
          {
            filename: "connect.py",
            code: `import asyncio
from mcp.client.sse import sse_client
from mcp import ClientSession

async def main():
    async with sse_client("${mcpUrl}") as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # List available tools
            tools = await session.list_tools()
            print([t.name for t in tools.tools])

            # Call a tool
            result = await session.call_tool(
                "search_articles",
                arguments={"query": "Trump", "limit": 5}
            )
            print(result.content[0].text)

asyncio.run(main())`,
          },
        ],
      },
      {
        label: "LangChain / LangGraph",
        icon: <AccountTreeIcon />,
        description:
          "Integrate with LangChain and LangGraph to build agentic workflows. Works with any LangChain-supported LLM — OpenAI, Anthropic, local models, etc.",
        prerequisites:
          "pip install langchain-mcp-adapters langgraph langchain-openai",
        blocks: [
          {
            filename: "agent.py",
            code: `from langchain_mcp_adapters.tools import load_mcp_tools
from mcp.client.sse import sse_client
from mcp import ClientSession
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

async def main():
    async with sse_client("${mcpUrl}") as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await load_mcp_tools(session)

            # Swap ChatOpenAI for any LangChain-supported LLM
            llm = ChatOpenAI(model="gpt-4o")
            agent = create_react_agent(llm, tools)

            result = await agent.ainvoke({
                "messages": [{"role": "user", "content": "What are the latest news about Trump?"}]
            })
            print(result["messages"][-1].content)

asyncio.run(main())`,
          },
        ],
      },
      {
        label: "Raw HTTP / SSE",
        icon: <HttpIcon />,
        description:
          "The MCP transport uses Server-Sent Events (SSE) + JSON-RPC. Any HTTP client can connect — no SDK required. This works with any language or framework.",
        prerequisites: null,
        blocks: [
          {
            filename: "Step 1 — Open SSE stream",
            code: `curl -N ${mcpUrl}
# event: endpoint
# data: /mcp/messages/?session_id=abc123`,
          },
          {
            filename: "Step 2 — Initialize session",
            code: `curl -X POST "${mcpUrl.replace("/sse", "")}/messages/?session_id=abc123" \\
  -H "Content-Type: application/json" \\
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
      "protocolVersion": "2024-11-05",
      "capabilities": {},
      "clientInfo": { "name": "my-client", "version": "1.0" }
    }
  }'`,
          },
          {
            filename: "Step 3 — List tools",
            code: `curl -X POST "${mcpUrl.replace("/sse", "")}/messages/?session_id=abc123" \\
  -H "Content-Type: application/json" \\
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'`,
          },
          {
            filename: "Step 4 — Call a tool",
            code: `curl -X POST "${mcpUrl.replace("/sse", "")}/messages/?session_id=abc123" \\
  -H "Content-Type: application/json" \\
  -d '{
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
      "name": "search_articles",
      "arguments": { "query": "Iran", "limit": 5 }
    }
  }'`,
          },
        ],
      },
    ],
    [mcpUrl]
  );

  return (
    <Box>
      {/* ── Header ── */}
      <Typography variant="h4" sx={{ fontWeight: 700, mb: 0.5 }}>
        Connect Your LLM
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 4 }}>
        CooNet exposes its news database over the{" "}
        <strong>Model Context Protocol (MCP)</strong> — an open standard that
        lets <strong>any</strong> compatible LLM or agent (Claude, GPT-4,
        Gemini, Llama, Mistral, or your own) query Croatian news articles using
        natural language.
      </Typography>

      {/* ── Live MCP Endpoint ── */}
      <Alert
        severity="info"
        sx={{ mb: 4, alignItems: "center" }}
        action={
          <Tooltip title="Copy URL">
            <IconButton size="small" onClick={() => handleCopy(mcpUrl)}>
              <ContentCopyIcon fontSize="small" />
            </IconButton>
          </Tooltip>
        }
      >
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          Your MCP Endpoint
        </Typography>
        <Typography
          variant="body2"
          sx={{ fontFamily: "monospace", mt: 0.5 }}
        >
          {mcpUrl}
        </Typography>
      </Alert>

      {/* ── Connection Methods ── */}
      <Card sx={{ mb: 4 }}>
        <Tabs
          value={tabIndex}
          onChange={(_, v) => setTabIndex(v)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: 1, borderColor: "divider" }}
        >
          {tabs.map((tab, i) => (
            <Tab
              key={i}
              label={tab.label}
              icon={tab.icon}
              iconPosition="start"
              sx={{ textTransform: "none", minHeight: 48 }}
            />
          ))}
        </Tabs>

        {tabs.map((tab, i) => (
          <TabPanel key={i} value={tabIndex} index={i}>
            <Typography variant="body1" sx={{ mb: 2 }}>
              {tab.description}
            </Typography>

            {tab.prerequisites && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  Prerequisites
                </Typography>
                <Box
                  component="code"
                  sx={{
                    fontFamily: "monospace",
                    fontSize: 13,
                    display: "block",
                    mt: 0.5,
                  }}
                >
                  {tab.prerequisites}
                </Box>
              </Alert>
            )}

            {tab.blocks.map((block, j) => (
              <CodeSnippet
                key={j}
                code={block.code}
                filename={block.filename}
                onCopy={handleCopy}
              />
            ))}
          </TabPanel>
        ))}
      </Card>

      {/* ── Available Tools ── */}
      <Card sx={{ mb: 4 }}>
        <CardContent sx={{ pb: 0 }}>
          <Typography variant="h6" sx={{ fontWeight: 600, mb: 2 }}>
            Available Tools
          </Typography>
        </CardContent>
        {TOOLS.map((tool, i) => (
          <Accordion key={i} disableGutters elevation={0}>
            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
              <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                {tool.icon}
                <Chip
                  label={tool.name}
                  size="small"
                  sx={{
                    fontFamily: "monospace",
                    fontSize: 12,
                    bgcolor: alpha(theme.palette.primary.main, 0.08),
                  }}
                />
              </Box>
            </AccordionSummary>
            <AccordionDetails>
              <Typography variant="body2" color="text.secondary">
                {tool.description}
              </Typography>
            </AccordionDetails>
          </Accordion>
        ))}
      </Card>

      {/* ── Query Patterns ── */}
      <Card>
        <CardContent>
          <Typography variant="h6" sx={{ fontWeight: 600, mb: 2 }}>
            Typical LLM Query Patterns
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 600 }}>User Question</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>LLM Calls</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {QUERY_PATTERNS.map((qp, i) => (
                <TableRow key={i}>
                  <TableCell>{qp.question}</TableCell>
                  <TableCell
                    sx={{ fontFamily: "monospace", fontSize: 13 }}
                  >
                    {qp.calls}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* ── Copy snackbar ── */}
      <Snackbar
        open={snackOpen}
        autoHideDuration={2000}
        onClose={() => setSnackOpen(false)}
        message="Copied to clipboard"
        anchorOrigin={{ vertical: "bottom", horizontal: "center" }}
      />
    </Box>
  );
}

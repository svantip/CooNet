import { useState } from "react";
import {
  Box,
  Typography,
  Card,
  CardContent,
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
  Stepper,
  Step,
  StepLabel,
  StepContent,
} from "@mui/material";
import { Highlight, themes } from "prism-react-renderer";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import BarChartIcon from "@mui/icons-material/BarChart";
import RssFeedIcon from "@mui/icons-material/RssFeed";
import CategoryIcon from "@mui/icons-material/Category";
import SearchIcon from "@mui/icons-material/Search";
import DescriptionIcon from "@mui/icons-material/Description";
import PersonIcon from "@mui/icons-material/Person";
import AccountTreeIcon from "@mui/icons-material/AccountTree";
import BookmarkIcon from "@mui/icons-material/Bookmark";

/* ------------------------------------------------------------------ */
/*  Helper components                                                  */
/* ------------------------------------------------------------------ */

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

const DB_URL_PLACEHOLDER = "postgresql+asyncpg://coonet:coonet_dev@localhost:5432/coonet";

const TOOLS = [
  {
    name: "get_stats()",
    description:
      "Database statistics: total articles, portals, entity count, date range, and 7-day activity. Call this first to understand the dataset.",
    icon: <BarChartIcon />,
  },
  {
    name: "list_portals()",
    description:
      "All news portals with IDs, status, and last scrape time. Use portal IDs to filter search_articles.",
    icon: <RssFeedIcon />,
  },
  {
    name: "list_categories()",
    description:
      "All distinct article categories. Use these values to filter search_articles(category=...).",
    icon: <CategoryIcon />,
  },
  {
    name: "search_articles(query?, portal_id?, category?, date_from?, date_to?, page, limit)",
    description:
      "Keyword search across titles and summaries. Returns headlines only — use get_article(id) for full content. For entity-based lookup, use get_articles_by_entity instead.",
    icon: <SearchIcon />,
  },
  {
    name: "get_article(article_id, include_entities?)",
    description:
      "Full article content by ID (truncated to ~15,000 chars). Set include_entities=true for NER tags (PER, ORG, LOC).",
    icon: <DescriptionIcon />,
  },
  {
    name: "get_entity_mentions(entity_type?, limit)",
    description:
      "Most frequently mentioned entities across all articles. Filter by PER (people), ORG (organizations), LOC (locations).",
    icon: <PersonIcon />,
  },
  {
    name: "get_entity_co_occurrences(entity_text, entity_type?, limit)",
    description:
      "Relationship discovery: entities that frequently appear in the same articles as a given entity.",
    icon: <AccountTreeIcon />,
  },
  {
    name: "get_articles_by_entity(entity_text, entity_type?, date_from?, date_to?, page, limit, include_content?, deduplicate?)",
    description:
      "Articles mentioning a specific entity via NER tags. More precise than keyword search. Set deduplicate=true to suppress cross-portal duplicates.",
    icon: <BookmarkIcon />,
  },
];

const QUERY_PATTERNS = [
  {
    question: "What's in the news today?",
    calls: 'get_stats() \u2192 search_articles(date_from="today")',
  },
  {
    question: "Latest news about Trump",
    calls: 'get_articles_by_entity("Trump", "PER")',
  },
  {
    question: "Sports news",
    calls: 'list_categories() \u2192 search_articles(category="Sport")',
  },
  {
    question: "Give me details on this article",
    calls: "get_article(id, include_entities=true)",
  },
  {
    question: "Who is mentioned the most?",
    calls: 'get_entity_mentions(entity_type="PER")',
  },
  {
    question: "Who is connected to HDZ?",
    calls: 'get_entity_co_occurrences("HDZ")',
  },
  {
    question: "News from index.hr about politics",
    calls: 'list_portals() \u2192 search_articles(portal_id=1, category="Politika")',
  },
];

/* ------------------------------------------------------------------ */
/*  Main component                                                     */
/* ------------------------------------------------------------------ */

export default function McpConnect() {
  const [snackOpen, setSnackOpen] = useState(false);
  const theme = useTheme();

  const handleCopy = (text: string) => {
    navigator.clipboard.writeText(text);
    setSnackOpen(true);
  };

  const claudeCodeConfig = `{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": {
        "DATABASE_URL": "${DB_URL_PLACEHOLDER}"
      }
    }
  }
}`;

  const claudeDesktopConfig = `{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": {
        "DATABASE_URL": "${DB_URL_PLACEHOLDER}"
      }
    }
  }
}`;

  return (
    <Box>
      {/* ── Header ── */}
      <Typography className="animate-in stagger-1" variant="h4" sx={{ fontWeight: 700, mb: 0.5 }}>
        Connect Your LLM
      </Typography>
      <Typography className="animate-in stagger-1" variant="body2" color="text.secondary" sx={{ mb: 4 }}>
        CooNet exposes its news database over the{" "}
        <strong>Model Context Protocol (MCP)</strong>. Any compatible LLM or
        agent can query Croatian news articles, entities, and trends using
        natural language. Setup takes under a minute.
      </Typography>

      {/* ── Quick Setup ── */}
      <Card className="animate-in stagger-2" sx={{ mb: 4 }}>
        <CardContent>
          <Typography variant="h6" sx={{ fontWeight: 600, mb: 3 }}>
            Setup
          </Typography>

          <Stepper orientation="vertical" activeStep={-1}>
            {/* Step 1 */}
            <Step active>
              <StepLabel>
                <Typography variant="subtitle2">Install the package</Typography>
              </StepLabel>
              <StepContent>
                <CodeSnippet
                  code="pip install coonet-mcp"
                  onCopy={handleCopy}
                />
              </StepContent>
            </Step>

            {/* Step 2 */}
            <Step active>
              <StepLabel>
                <Typography variant="subtitle2">Add the config</Typography>
              </StepLabel>
              <StepContent>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                  The only thing you need is your database connection string.
                  Replace the DATABASE_URL below with your own if it differs.
                </Typography>

                <Typography variant="body2" sx={{ fontWeight: 600, mt: 2, mb: 0.5 }}>
                  Claude Code
                </Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                  Place this file at your project root. Claude Code picks it up automatically.
                </Typography>
                <CodeSnippet
                  code={claudeCodeConfig}
                  filename=".mcp.json"
                  onCopy={handleCopy}
                />

                <Typography variant="body2" sx={{ fontWeight: 600, mt: 2, mb: 0.5 }}>
                  Claude Desktop
                </Typography>
                <CodeSnippet
                  code={claudeDesktopConfig}
                  filename="~/Library/Application Support/Claude/claude_desktop_config.json"
                  onCopy={handleCopy}
                />
              </StepContent>
            </Step>

            {/* Step 3 */}
            <Step active>
              <StepLabel>
                <Typography variant="subtitle2">Start asking questions</Typography>
              </StepLabel>
              <StepContent>
                <Typography variant="body2" color="text.secondary">
                  That's it. The MCP server connects directly to your database and
                  exposes 8 tools. Your LLM will discover and use them automatically.
                </Typography>
              </StepContent>
            </Step>
          </Stepper>
        </CardContent>
      </Card>

      {/* ── What you need ── */}
      <Alert severity="info" sx={{ mb: 4 }}>
        <Typography variant="body2">
          <strong>All you need is a database connection string.</strong>{" "}
          The <code>coonet-mcp</code> package handles everything else — it
          connects to your PostgreSQL database and exposes CooNet's full
          article and entity data to your LLM.
        </Typography>
      </Alert>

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
            Example Queries
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Just ask in natural language. The LLM picks the right tools automatically.
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 600 }}>You ask</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>LLM calls</TableCell>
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

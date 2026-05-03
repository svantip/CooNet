import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  FormControl,
  IconButton,
  InputLabel,
  LinearProgress,
  MenuItem,
  Paper,
  Select,
  Stack,
  Step,
  StepLabel,
  Stepper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
  alpha,
  useTheme,
} from "@mui/material";
import UploadFileIcon from "@mui/icons-material/UploadFile";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import CancelIcon from "@mui/icons-material/Cancel";
import RestartAltIcon from "@mui/icons-material/RestartAlt";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import CheckIcon from "@mui/icons-material/Check";
import {
  type ImportJob,
  type ImportRowIssue,
  type Portal,
  type ValidationReport,
  cancelImportJob,
  getErrorMessage,
  getImportJob,
  getPortals,
  startImport,
  validateImport,
} from "../api/client";

const STEP_LABELS = ["Upload", "Review", "Import"] as const;

const SAMPLE_NDJSON = `{"url": "https://example.hr/clanak-1", "title": "Naslov članka", "published": "2026-04-01T08:30:00+02:00", "category": "Politika", "content": "Tekst članka..."}
{"url": "https://example.hr/clanak-2", "title": "Drugi naslov", "published": "2026-04-02T09:15:00+02:00", "category": "Sport", "content": "Tekst..."}`;

const CANONICAL_CATEGORIES = [
  "Politika",
  "Svijet",
  "Regija",
  "Gospodarstvo",
  "Sport",
  "Kultura",
  "Tehnologija",
  "Zabava",
  "Životni stil",
  "Kronika",
  "Vrijeme",
  "Kolumne",
  "Vijesti",
];

type SchemaField = {
  name: string;
  type: string;
  required: boolean;
  notes: string;
};

const SCHEMA_FIELDS: SchemaField[] = [
  { name: "url", type: "string", required: true, notes: "Unique key, ≤ 1000 chars." },
  { name: "title", type: "string", required: true, notes: "Article headline." },
  {
    name: "published",
    type: "ISO-8601 string",
    required: false,
    notes: "e.g. 2026-04-01T08:30:00+02:00. Naive timestamps are treated as UTC.",
  },
  {
    name: "content",
    type: "string",
    required: false,
    notes: "Body text. NER is skipped if missing.",
  },
  {
    name: "category",
    type: "string",
    required: false,
    notes: "Free-form. Normalized to a canonical bucket on insert; unknown values become \"Ostalo\"; junk values (horoscope, promo, video-only) are dropped.",
  },
  { name: "summary", type: "string", required: false, notes: "Optional lede / dek." },
  {
    name: "raw_content",
    type: "string",
    required: false,
    notes: "Pre-cleaning HTML/text, used by junk-pattern restore.",
  },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function StatChip({
  label,
  value,
  color,
}: {
  label: string;
  value: number | string;
  color: "primary" | "success" | "warning" | "error" | "default";
}) {
  const theme = useTheme();
  const palette =
    color === "default"
      ? theme.palette.text.primary
      : theme.palette[color].main;
  return (
    <Paper
      sx={{
        p: 2,
        flex: 1,
        minWidth: 140,
        borderRadius: 2,
        bgcolor: alpha(palette, 0.08),
        border: `1px solid ${alpha(palette, 0.2)}`,
      }}
      elevation={0}
    >
      <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600 }}>
        {label}
      </Typography>
      <Typography
        variant="h4"
        sx={{ fontWeight: 700, color: palette, mt: 0.5 }}
      >
        {value}
      </Typography>
    </Paper>
  );
}

function IssuesTable({ issues }: { issues: ImportRowIssue[] }) {
  if (issues.length === 0) {
    return (
      <Typography variant="body2" color="text.secondary" sx={{ py: 2 }}>
        No issues found.
      </Typography>
    );
  }
  return (
    <TableContainer component={Paper} elevation={0} variant="outlined">
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell>Line</TableCell>
            <TableCell>Severity</TableCell>
            <TableCell>Reason</TableCell>
            <TableCell>URL</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {issues.map((issue, idx) => (
            <TableRow key={`${issue.line_number}-${idx}`}>
              <TableCell>{issue.line_number}</TableCell>
              <TableCell>
                <Chip
                  size="small"
                  label={issue.severity}
                  color={issue.severity === "error" ? "error" : "warning"}
                />
              </TableCell>
              <TableCell>{issue.reason}</TableCell>
              <TableCell
                sx={{
                  maxWidth: 320,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                  fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                  fontSize: 12,
                }}
              >
                {issue.url ?? "—"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

export default function ArticleImport() {
  const theme = useTheme();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [step, setStep] = useState(0);
  const [portals, setPortals] = useState<Portal[]>([]);
  const [portalsLoading, setPortalsLoading] = useState(true);
  const [portalId, setPortalId] = useState<number | "">("");
  const [file, setFile] = useState<File | null>(null);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [validating, setValidating] = useState(false);
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [starting, setStarting] = useState(false);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setPortalsLoading(true);
      try {
        const list = await getPortals();
        if (!cancelled) setPortals(list);
      } catch (err) {
        if (!cancelled) setError(getErrorMessage(err, "Failed to load portals"));
      } finally {
        if (!cancelled) setPortalsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Poll job status while it's active.
  useEffect(() => {
    if (!job || job.status === "succeeded" || job.status === "failed" || job.status === "cancelled") {
      return;
    }
    const interval = window.setInterval(async () => {
      try {
        const fresh = await getImportJob(job.id);
        setJob(fresh);
      } catch (err) {
        setError(getErrorMessage(err, "Failed to refresh job status"));
      }
    }, 2000);
    return () => window.clearInterval(interval);
  }, [job]);

  const selectedPortalName = useMemo(
    () => portals.find((p) => p.id === portalId)?.name ?? "",
    [portals, portalId],
  );

  const canValidate = !!file && portalId !== "" && !validating;

  const handleFile = (selected: File | null) => {
    setFile(selected);
    setReport(null);
    setUploadProgress(0);
  };

  const handleCopySample = async () => {
    try {
      await navigator.clipboard.writeText(SAMPLE_NDJSON);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setError("Could not copy to clipboard");
    }
  };

  const handleValidate = async () => {
    if (!file || portalId === "") return;
    setValidating(true);
    setError("");
    setUploadProgress(0);
    try {
      const result = await validateImport(file, Number(portalId), (loaded, total) => {
        setUploadProgress(Math.round((loaded / total) * 100));
      });
      setReport(result);
      setStep(1);
    } catch (err) {
      setError(getErrorMessage(err, "Validation failed"));
    } finally {
      setValidating(false);
    }
  };

  const handleStart = async () => {
    if (!report || portalId === "") return;
    setStarting(true);
    setError("");
    try {
      const ack = await startImport(report.file_token, Number(portalId));
      const fresh = await getImportJob(ack.job_id);
      setJob(fresh);
      setStep(2);
    } catch (err) {
      setError(getErrorMessage(err, "Could not start import"));
    } finally {
      setStarting(false);
    }
  };

  const handleCancel = async () => {
    if (!job) return;
    try {
      await cancelImportJob(job.id);
    } catch (err) {
      setError(getErrorMessage(err, "Cancel failed"));
    }
  };

  const handleReset = () => {
    setStep(0);
    setFile(null);
    setReport(null);
    setJob(null);
    setUploadProgress(0);
    setError("");
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  return (
    <Box>
      <Box sx={{ mb: 4 }}>
        <Typography variant="h4">Article import</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          Bulk-load pre-scraped articles from an NDJSON file. Duplicate URLs are
          skipped and entity tagging runs inline at the end.
        </Typography>
      </Box>

      <Stepper activeStep={step} sx={{ mb: 4 }}>
        {STEP_LABELS.map((label) => (
          <Step key={label}>
            <StepLabel>{label}</StepLabel>
          </Step>
        ))}
      </Stepper>

      {error && (
        <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError("")}>
          {error}
        </Alert>
      )}

      {step === 0 && (
        <Card>
          <CardContent sx={{ p: 3 }}>
            <Stack spacing={3}>
              {/* ── Schema reference (shown FIRST so importers know the format) ── */}
              <Box>
                <Typography variant="h6" sx={{ mb: 0.5 }}>
                  File format
                </Typography>
                <Typography
                  variant="body2"
                  color="text.secondary"
                  sx={{ mb: 2 }}
                >
                  One JSON object per line (NDJSON). Up to 200 000 rows;
                  gzipped (.ndjson.gz) is also accepted. Duplicate URLs are
                  skipped automatically.
                </Typography>

                <TableContainer component={Paper} variant="outlined">
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell sx={{ fontWeight: 600 }}>Field</TableCell>
                        <TableCell sx={{ fontWeight: 600 }}>Type</TableCell>
                        <TableCell sx={{ fontWeight: 600 }}>Required</TableCell>
                        <TableCell sx={{ fontWeight: 600 }}>Notes</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {SCHEMA_FIELDS.map((field) => (
                        <TableRow key={field.name}>
                          <TableCell
                            sx={{
                              fontFamily:
                                "'JetBrains Mono', 'Fira Code', monospace",
                              fontSize: 13,
                              fontWeight: 600,
                              whiteSpace: "nowrap",
                            }}
                          >
                            {field.name}
                          </TableCell>
                          <TableCell sx={{ fontSize: 13, whiteSpace: "nowrap" }}>
                            {field.type}
                          </TableCell>
                          <TableCell>
                            {field.required ? (
                              <Chip label="required" size="small" color="primary" />
                            ) : (
                              <Typography
                                variant="caption"
                                color="text.disabled"
                              >
                                optional
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell sx={{ fontSize: 13 }}>
                            {field.notes}
                            {field.name === "category" && (
                              <Box
                                sx={{
                                  mt: 1,
                                  display: "flex",
                                  flexWrap: "wrap",
                                  gap: 0.5,
                                }}
                              >
                                {CANONICAL_CATEGORIES.map((c) => (
                                  <Chip
                                    key={c}
                                    label={c}
                                    size="small"
                                    variant="outlined"
                                  />
                                ))}
                              </Box>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>

                <Box sx={{ mt: 2, position: "relative" }}>
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ display: "block", mb: 0.5 }}
                  >
                    Sample
                  </Typography>
                  <Box
                    component="pre"
                    sx={{
                      p: 2,
                      pr: 6,
                      bgcolor: alpha(theme.palette.text.primary, 0.04),
                      borderRadius: 2,
                      overflowX: "auto",
                      fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                      fontSize: 12,
                      m: 0,
                    }}
                  >
                    {SAMPLE_NDJSON}
                  </Box>
                  <Tooltip title={copied ? "Copied" : "Copy sample"}>
                    <IconButton
                      onClick={handleCopySample}
                      size="small"
                      sx={{
                        position: "absolute",
                        top: 24,
                        right: 8,
                        bgcolor: alpha(theme.palette.background.paper, 0.8),
                        "&:hover": {
                          bgcolor: theme.palette.background.paper,
                        },
                      }}
                    >
                      {copied ? (
                        <CheckIcon fontSize="small" color="success" />
                      ) : (
                        <ContentCopyIcon fontSize="small" />
                      )}
                    </IconButton>
                  </Tooltip>
                </Box>
              </Box>

              {/* ── Portal + file picker ─────────────────────────────────── */}
              <FormControl fullWidth>
                <InputLabel id="portal-select-label">Portal</InputLabel>
                <Select
                  labelId="portal-select-label"
                  label="Portal"
                  value={portalId}
                  onChange={(event) => setPortalId(Number(event.target.value))}
                  disabled={portalsLoading}
                >
                  {portals.map((p) => (
                    <MenuItem key={p.id} value={p.id}>
                      {p.name}
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>

              <Box>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".ndjson,.jsonl,.gz,application/x-ndjson,application/json"
                  style={{ display: "none" }}
                  onChange={(event) =>
                    handleFile(event.target.files?.[0] ?? null)
                  }
                />
                <Paper
                  variant="outlined"
                  sx={{
                    p: 4,
                    textAlign: "center",
                    cursor: "pointer",
                    borderStyle: "dashed",
                    borderWidth: 2,
                    borderColor: file ? "primary.main" : "divider",
                    bgcolor: file
                      ? alpha(theme.palette.primary.main, 0.04)
                      : "transparent",
                  }}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <UploadFileIcon
                    sx={{ fontSize: 40, color: "primary.main", mb: 1 }}
                  />
                  <Typography variant="body1" sx={{ fontWeight: 600 }}>
                    {file ? file.name : "Click to choose an NDJSON file"}
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    {file
                      ? formatBytes(file.size)
                      : "Up to 200 000 rows. Gzipped (.ndjson.gz) is also accepted."}
                  </Typography>
                </Paper>
              </Box>

              {validating && uploadProgress > 0 && uploadProgress < 100 && (
                <Box>
                  <LinearProgress
                    variant="determinate"
                    value={uploadProgress}
                  />
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ mt: 0.5, display: "block" }}
                  >
                    Uploading… {uploadProgress}%
                  </Typography>
                </Box>
              )}
              {validating && uploadProgress >= 100 && (
                <Box>
                  <LinearProgress />
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ mt: 0.5, display: "block" }}
                  >
                    Parsing and validating on the server…
                  </Typography>
                </Box>
              )}

              <Box>
                <Button
                  variant="contained"
                  size="large"
                  onClick={handleValidate}
                  disabled={!canValidate}
                  startIcon={
                    validating ? (
                      <CircularProgress color="inherit" size={18} />
                    ) : (
                      <UploadFileIcon />
                    )
                  }
                >
                  Validate file
                </Button>
              </Box>
            </Stack>
          </CardContent>
        </Card>
      )}

      {step === 1 && report && (
        <Card>
          <CardContent sx={{ p: 3 }}>
            <Stack spacing={3}>
              <Box>
                <Typography variant="h6">Validation summary</Typography>
                <Typography variant="body2" color="text.secondary">
                  Portal: <strong>{selectedPortalName}</strong> · File:{" "}
                  <strong>{file?.name}</strong>
                </Typography>
              </Box>

              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={2}
                sx={{ flexWrap: "wrap" }}
              >
                <StatChip
                  label="Total rows"
                  value={report.total_rows}
                  color="default"
                />
                <StatChip
                  label="Will insert"
                  value={Math.max(0, report.valid_rows - report.duplicate_count)}
                  color="success"
                />
                <StatChip
                  label="Duplicates (skipped)"
                  value={report.duplicate_count}
                  color="warning"
                />
                <StatChip
                  label="Errors"
                  value={report.error_count}
                  color="error"
                />
                <StatChip
                  label="Warnings"
                  value={report.warning_count}
                  color="warning"
                />
              </Stack>

              {report.error_sample.length > 0 && (
                <Box>
                  <Typography variant="subtitle2" sx={{ mb: 1 }}>
                    First {report.error_sample.length} issues
                  </Typography>
                  <IssuesTable issues={report.error_sample} />
                </Box>
              )}

              <Stack direction="row" spacing={2}>
                <Button variant="outlined" onClick={handleReset}>
                  Back
                </Button>
                <Button
                  variant="contained"
                  startIcon={
                    starting ? (
                      <CircularProgress color="inherit" size={18} />
                    ) : (
                      <PlayArrowIcon />
                    )
                  }
                  disabled={
                    starting ||
                    report.valid_rows - report.duplicate_count <= 0
                  }
                  onClick={handleStart}
                >
                  Start import
                </Button>
              </Stack>
            </Stack>
          </CardContent>
        </Card>
      )}

      {step === 2 && job && (
        <Card>
          <CardContent sx={{ p: 3 }}>
            <Stack spacing={3}>
              <Box>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
                  <Typography variant="h6">Import #{job.id}</Typography>
                  <Chip
                    size="small"
                    label={job.status}
                    color={
                      job.status === "succeeded"
                        ? "success"
                        : job.status === "failed"
                          ? "error"
                          : job.status === "cancelled"
                            ? "default"
                            : "primary"
                    }
                  />
                  {job.phase && (
                    <Chip size="small" variant="outlined" label={job.phase} />
                  )}
                </Stack>
                {(job.status === "queued" || job.status === "running") && (
                  <Box sx={{ mt: 1 }}>
                    <LinearProgress
                      variant={
                        job.total_rows > 0 ? "determinate" : "indeterminate"
                      }
                      value={
                        job.total_rows > 0
                          ? Math.min(
                              100,
                              Math.round((job.processed / job.total_rows) * 100),
                            )
                          : undefined
                      }
                    />
                    <Typography
                      variant="caption"
                      color="text.secondary"
                      sx={{ mt: 0.5, display: "block" }}
                    >
                      {job.processed} / {job.total_rows || "?"} processed
                    </Typography>
                  </Box>
                )}
              </Box>

              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={2}
                sx={{ flexWrap: "wrap" }}
              >
                <StatChip
                  label="Inserted"
                  value={job.inserted}
                  color="success"
                />
                <StatChip
                  label="Skipped (duplicates)"
                  value={job.skipped_duplicates}
                  color="warning"
                />
                <StatChip
                  label="Errors"
                  value={job.error_count}
                  color="error"
                />
                <StatChip
                  label="New entities"
                  value={job.new_entity_count}
                  color="primary"
                />
              </Stack>

              {job.error_message && (
                <Alert severity="error">{job.error_message}</Alert>
              )}

              {job.error_sample.length > 0 && (
                <Box>
                  <Typography variant="subtitle2" sx={{ mb: 1 }}>
                    Sample issues
                  </Typography>
                  <IssuesTable issues={job.error_sample} />
                </Box>
              )}

              <Stack direction="row" spacing={2}>
                {(job.status === "queued" || job.status === "running") && (
                  <Button
                    variant="outlined"
                    color="warning"
                    startIcon={<CancelIcon />}
                    onClick={handleCancel}
                  >
                    Cancel
                  </Button>
                )}
                {(job.status === "succeeded" ||
                  job.status === "failed" ||
                  job.status === "cancelled") && (
                  <Button
                    variant="contained"
                    startIcon={<RestartAltIcon />}
                    onClick={handleReset}
                  >
                    Run another import
                  </Button>
                )}
              </Stack>
            </Stack>
          </CardContent>
        </Card>
      )}
    </Box>
  );
}

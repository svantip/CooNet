import { useEffect, useRef, useCallback } from "react";
import { getApiKey } from "../api/client";

export type SSEEventType =
  | "connected"
  | "scrape_started"
  | "portal_complete"
  | "scrape_complete"
  | "junk_reprocess_started"
  | "junk_reprocess_progress"
  | "junk_reprocess_complete";

export interface ScrapeStartedData {
  run_id: number;
  trigger: string;
  total_portals: number;
}

export interface PortalCompleteData {
  run_id: number;
  portal_id: number;
  portal_name: string;
  success: boolean;
  articles_new: number;
  completed: number;
  total: number;
}

export interface ScrapeCompleteData {
  run_id: number;
  status: string;
  total_articles: number;
  total_errors: number;
  summary: string;
}

export interface JunkReprocessStartedData {
  job_id: number;
  pattern_ids: number[];
  pattern_id?: number | null;
  pattern?: string;
  total: number;
  mode: "apply" | "restore";
}

export interface JunkReprocessProgressData {
  job_id: number;
  pattern_ids: number[];
  pattern_id?: number | null;
  processed: number;
  total: number;
  mode: "apply" | "restore";
  phase?: "scanning" | "cleaning" | "ner" | "finalizing";
}

export interface JunkReprocessCompleteData {
  job_id: number;
  pattern_ids: number[];
  pattern_id?: number | null;
  changed: number;
  total: number;
  mode: "apply" | "restore";
  cancelled?: boolean;
  error?: string;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type EventHandler = (data: any) => void;

/**
 * Hook that maintains an SSE connection to /api/events.
 * Automatically reconnects on disconnect with exponential backoff.
 */
export function useSSE(handlers: Partial<Record<SSEEventType, EventHandler>>) {
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  const sourceRef = useRef<EventSource | null>(null);
  const retryRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  const retryDelayRef = useRef(1000);

  const connect = useCallback(() => {
    if (sourceRef.current) {
      sourceRef.current.close();
    }

    // EventSource cannot send custom headers, so the API key travels as a
    // query param. Defer connecting until a key is present (the dashboard is
    // behind RequireAuth, but useSSE may mount before the key is set).
    const key = getApiKey();
    if (!key) {
      retryRef.current = setTimeout(connect, 1000);
      return;
    }

    const es = new EventSource(`/api/events?key=${encodeURIComponent(key)}`);
    sourceRef.current = es;

    const eventTypes: SSEEventType[] = [
      "connected",
      "scrape_started",
      "portal_complete",
      "scrape_complete",
      "junk_reprocess_started",
      "junk_reprocess_progress",
      "junk_reprocess_complete",
    ];

    for (const type of eventTypes) {
      es.addEventListener(type, (e: MessageEvent) => {
        try {
          const data = JSON.parse(e.data);
          handlersRef.current[type]?.(data);
        } catch {
          // ignore malformed events
        }
      });
    }

    es.onopen = () => {
      retryDelayRef.current = 1000; // reset backoff on successful connection
    };

    es.onerror = () => {
      es.close();
      sourceRef.current = null;
      // Reconnect with exponential backoff (max 30s)
      const delay = retryDelayRef.current;
      retryDelayRef.current = Math.min(delay * 2, 30000);
      retryRef.current = setTimeout(connect, delay);
    };
  }, []);

  useEffect(() => {
    connect();
    return () => {
      if (retryRef.current) clearTimeout(retryRef.current);
      if (sourceRef.current) sourceRef.current.close();
    };
  }, [connect]);
}

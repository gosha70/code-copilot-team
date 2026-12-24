"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { api, RunReview } from "@/lib/api";
import { reviewPageState, shouldPollReview } from "@/lib/reviewView";
import RunReviewView, {
  EVIDENCE_ANCHOR,
  EvidencePane,
  ReviewNotFound,
} from "@/components/RunReview";
import { ErrorNote, Loading, describeError, useApi } from "@/components/ui";

// THE REVIEW PAGE OF ONE RUN (#532). Where the run stands, what changed
// since a person last looked, and what it is waiting for, from the
// record GET /api/runs/{key}/review derives on each request. It reads
// and never writes: the only other request is GET of one evidence file.
// Polls while the run has not concluded, as the Runs list does.

const POLL_MS = 5_000;

// Keyed on the run so a move to another run starts from nothing: no
// record, pane, poll cadence or evidence request carries over.
export default function RunReviewPage() {
  const params = useParams();
  const key = String(params.key ?? "");
  return <RunReviewOf key={key} runKey={key} />;
}

function RunReviewOf({ runKey: key }: { runKey: string }) {
  const [polling, setPolling] = useState(false);
  const [last, setLast] = useState<RunReview | null>(null);
  const [pane, setPane] = useState<EvidencePane>({ state: "idle" });
  // Each evidence request gets a token; only the latest one may set the pane.
  const asked = useRef(0);
  const { data, error, loading } = useApi(
    () => api.runReview(key),
    [key],
    polling ? POLL_MS : undefined,
  );

  useEffect(() => {
    if (data?.ok) setLast(data.report);
  }, [data]);
  useEffect(() => {
    setPolling(shouldPollReview(last));
  }, [last]);

  const open = useCallback(
    (id: string) => {
      const token = ++asked.current;
      setPane({ state: "loading", id });
      document
        .getElementById(EVIDENCE_ANCHOR)
        ?.scrollIntoView({ block: "start" });
      api.runEvidence(key, id).then((o) => {
        if (asked.current !== token) return;
        if (o.ok) setPane({ state: "text", body: o.report });
        else
          setPane({
            state: "error",
            id,
            message:
              o.status === 404
                ? `The file is no longer in the run's evidence list, or it left the ledger and the spec directory: nothing was read.`
                : describeError(new Error(o.message)),
          });
      });
    },
    [key],
  );

  if (last && last.key === key) {
    const refreshError =
      data && !data.ok ? describeError(new Error(data.message)) : error;
    return (
      <RunReviewView
        review={last}
        pane={pane}
        onOpen={open}
        refreshError={refreshError}
      />
    );
  }
  if (loading && !data) return <Loading />;
  if (error) return <ErrorNote error={error} />;
  if (!data) return <ErrorNote error="the API did not answer" />;
  if (reviewPageState(data) === "not-found")
    return <ReviewNotFound runKey={key} />;
  return (
    <ErrorNote
      error={
        data.ok
          ? `the API returned a record for a different run (${data.report.key})`
          : describeError(new Error(data.message))
      }
    />
  );
}

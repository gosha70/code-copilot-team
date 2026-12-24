// The review page of one auto-build run (#532), drawn from its review
// record. Presentation only: the page at app/runs/[key] fetches and
// polls; this draws, so the states script can render it from the
// committed fixture. It has no control that writes anything — the only
// buttons open an evidence file, which the page reads with a GET.

import Link from "next/link";
import type {
  EvidenceLinks,
  ReviewEscalation,
  ReviewGate,
  ReviewPhase,
  RunEvidence,
  RunReview,
} from "@/lib/api";
import {
  DECISION_ANCHOR,
  ENFORCEMENT_NOTE,
  NOTHING_TO_DECIDE,
  REVIEWER_TEXT_NOTE,
  advisoryNote,
  branchStalenessLine,
  changedFileGroups,
  checkpointAnchor,
  commitRangeLine,
  decisionHeadline,
  dispositionWord,
  evidenceLinkLabel,
  evidenceSizeLine,
  evidenceSummary,
  findingsLine,
  formatAt,
  gateAnchor,
  gateKindLabel,
  gateLabel,
  gateStyle,
  gatesByPhase,
  headerRows,
  lastCheckpointLine,
  missingFileLine,
  notFoundLine,
  phaseAnchor,
  phaseFinishLine,
  phaseTestsGate,
  phasesSince,
  recordedLine,
  resumableLine,
  reviewDecideRows,
  shortSha,
  statusStalenessLine,
  terminationResumeLine,
} from "@/lib/reviewView";

export type EvidencePane =
  | { state: "idle" }
  | { state: "loading"; id: string }
  | { state: "error"; id: string; message: string }
  | { state: "text"; body: RunEvidence };

export const EVIDENCE_ANCHOR = "evidence";

function Section({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section
      id={id}
      className="bg-white rounded-lg border border-slate-200 p-4 min-w-0"
    >
      <h2 className="font-semibold mb-3">{title}</h2>
      {children}
    </section>
  );
}

function Code({ children }: { children: React.ReactNode }) {
  return (
    <code className="font-mono text-xs bg-slate-100 text-slate-800 rounded px-1 break-all">
      {children}
    </code>
  );
}

/** The files an item stands on: a button per present file, and the path
 *  of each missing one said as missing — never a link to nothing. */
function Sources({
  review,
  links,
  onOpen,
}: {
  review: RunReview;
  links: EvidenceLinks;
  onOpen: (id: string) => void;
}) {
  if (!links.evidence.length && !links.missing.length) {
    return <span className="text-xs text-slate-600">no file recorded</span>;
  }
  return (
    <span className="text-xs inline-flex flex-wrap gap-x-2 gap-y-0.5 min-w-0">
      {links.evidence.map((id) => (
        <button
          key={id}
          type="button"
          className="text-blue-700 hover:underline break-all text-left"
          data-evidence={id}
          onClick={() => onOpen(id)}
        >
          {evidenceLinkLabel(review, id)}
        </button>
      ))}
      {links.missing.map((p) => (
        <span key={p} className="text-slate-600 break-all" data-missing={p}>
          {missingFileLine(p)}
        </span>
      ))}
    </span>
  );
}

function GateBadge({ gate }: { gate: ReviewGate }) {
  return (
    <span
      className={`inline-block px-2 py-0.5 rounded text-xs font-medium whitespace-nowrap ${gateStyle(gate)}`}
    >
      {gateLabel(gate)}
    </span>
  );
}

function GateRow({
  review,
  gate,
  onOpen,
}: {
  review: RunReview;
  gate: ReviewGate;
  onOpen: (id: string) => void;
}) {
  const d = gate.decision;
  return (
    <li
      id={gateAnchor(gate.id)}
      data-gate={gate.id}
      data-state={gate.state}
      className="py-2 min-w-0"
    >
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <GateBadge gate={gate} />
        <span className="font-medium text-sm">{gateKindLabel(gate)}</span>
        <span className="text-xs text-slate-600 font-mono">{gate.id}</span>
        <span className="text-xs text-slate-600">{recordedLine(gate)}</span>
      </div>
      {gate.detail && (
        <p className="text-sm text-slate-700 mt-1 break-words">{gate.detail}</p>
      )}
      {gate.escalation && (
        <p className="text-xs text-amber-900 mt-1">
          parked by escalation {gate.escalation} —{" "}
          <a href={`#${DECISION_ANCHOR}`} className="underline">
            see what needs a decision
          </a>
        </p>
      )}
      {d && (
        <div className="mt-1 text-xs text-slate-700 border-l-2 border-violet-300 pl-2">
          <p>
            Human decision: escalation {d.escalation || "not recorded"}
            {d.reason ? ` (${d.reason})` : ""}, resolved by{" "}
            {d.resolved_by || "no one recorded"} at {formatAt(d.resolved_at)}
          </p>
          <p>
            Resolution as recorded:{" "}
            {d.resolution || "no resolution text recorded"}
          </p>
          <p className="mt-0.5">
            Decision files:{" "}
            <Sources review={review} links={d} onOpen={onOpen} />
          </p>
        </div>
      )}
      <p className="mt-1 text-xs text-slate-600">
        Evidence: <Sources review={review} links={gate} onOpen={onOpen} />
      </p>
    </li>
  );
}

function EscalationBlock({
  review,
  esc,
  onOpen,
}: {
  review: RunReview;
  esc: ReviewEscalation;
  onOpen: (id: string) => void;
}) {
  const choices = reviewDecideRows(esc);
  return (
    <div
      className="mt-3 border-t border-slate-100 pt-3"
      data-escalation={esc.id ?? ""}
    >
      <p className="text-sm font-medium">
        Escalation {esc.id ?? "without an id"}:{" "}
        {esc.reason ?? "no reason recorded"}
        {esc.phase !== null ? ` (phase ${esc.phase})` : ""} ·{" "}
        {formatAt(esc.created)}
      </p>
      {esc.detail && (
        <p className="text-sm text-slate-700 mt-1 break-words">{esc.detail}</p>
      )}
      <p className="text-xs text-slate-600 mt-2">
        What the driver recorded for a person to do, word for word:
      </p>
      {esc.human_actions.length ? (
        <ul className="text-sm list-disc ml-5 mt-1 space-y-0.5">
          {esc.human_actions.map((a, i) => (
            <li key={i} className="break-words" data-human-action>
              {a}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-slate-700 mt-1">no actions recorded</p>
      )}
      <p className="text-xs text-slate-700 mt-1">{resumableLine(esc)}</p>
      {choices.length > 0 && (
        <div className="mt-2">
          <p className="text-xs text-slate-600">
            The three choices of the guarded review decision (run by a person,
            not here):
          </p>
          <ul className="text-sm mt-1 space-y-0.5">
            {choices.map((c) => (
              <li key={c.command}>
                <Code>{c.command}</Code> — {c.effect}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-slate-600 mt-1">
        Read first: <Sources review={review} links={esc} onOpen={onOpen} />
      </p>
    </div>
  );
}

function DecisionPanel({
  review,
  onOpen,
}: {
  review: RunReview;
  onOpen: (id: string) => void;
}) {
  const d = review.decision;
  if (!d) {
    return (
      <Section id={DECISION_ANCHOR} title="What needs a decision">
        <p className="text-sm text-slate-700" data-decision="none">
          {NOTHING_TO_DECIDE}
        </p>
      </Section>
    );
  }
  return (
    <Section id={DECISION_ANCHOR} title="What needs a decision">
      <div data-decision={d.kind}>
        <p className="text-sm font-medium text-amber-900">
          {decisionHeadline(d)}
        </p>
        {d.detail && (
          <p className="text-sm text-slate-700 mt-1 break-words">{d.detail}</p>
        )}
        {d.escalations.map((e, i) => (
          <EscalationBlock
            key={e.id ?? i}
            review={review}
            esc={e}
            onOpen={onOpen}
          />
        ))}
        {d.signoff && (
          <div className="mt-3 border-t border-slate-100 pt-3 text-sm">
            <p>
              To sign the milestone off, add the line{" "}
              <Code>{d.signoff.line}</Code> to <Code>{d.signoff.file}</Code>
            </p>
            <p className="text-xs text-slate-600 mt-1">
              File:{" "}
              <Sources review={review} links={d.signoff} onOpen={onOpen} />
            </p>
          </div>
        )}
        {d.resume_command && (
          <p className="text-sm mt-2">
            Then continue with <Code>{d.resume_command}</Code>
          </p>
        )}
        {d.kind === "terminated" && (
          <p className="text-sm text-slate-700 mt-2">
            {terminationResumeLine(d)}
          </p>
        )}
        <p className="text-xs text-slate-600 mt-2">
          Run report: <Sources review={review} links={d} onOpen={onOpen} />
        </p>
      </div>
    </Section>
  );
}

function ChangedFiles({ phase }: { phase: ReviewPhase }) {
  const groups = changedFileGroups(phase);
  if ("reason" in groups) {
    return (
      <p className="text-xs text-slate-600">
        Changed files not listed: {groups.reason}. Commits{" "}
        {commitRangeLine(phase)}.
      </p>
    );
  }
  const row = (f: { status: string; path: string }, i: number) => (
    <li
      key={`${f.status}:${f.path}:${i}`}
      className="font-mono text-xs break-all"
    >
      {f.status} {f.path}
    </li>
  );
  return (
    <div className="text-xs">
      <p className="text-slate-600">
        Commits {commitRangeLine(phase)} · {phase.changed_files?.length ?? 0}{" "}
        changed file
        {phase.changed_files?.length === 1 ? "" : "s"}
      </p>
      {groups.spec.length > 0 && (
        <>
          <p className="mt-1 font-medium text-violet-800">
            Spec, plan and task files
          </p>
          <ul data-spec-files>{groups.spec.map(row)}</ul>
        </>
      )}
      {groups.other.length > 0 && (
        <>
          <p className="mt-1 font-medium text-slate-700">Other files</p>
          <ul>{groups.other.map(row)}</ul>
        </>
      )}
    </div>
  );
}

function Findings({
  review,
  phase,
  onOpen,
}: {
  review: RunReview;
  phase: ReviewPhase;
  onOpen: (id: string) => void;
}) {
  const f = phase.findings;
  return (
    <div className="mt-2 text-xs" data-findings={phase.n ?? ""}>
      <p className="text-slate-700">Reviewer findings: {findingsLine(phase)}</p>
      {f && (
        <>
          <p className="text-slate-600 italic">{REVIEWER_TEXT_NOTE}</p>
          {f.items.length > 0 && (
            <ul className="mt-1 space-y-1">
              {f.items.map((it, i) => (
                <li
                  key={`${it.id ?? "noid"}-${i}`}
                  className="border-l-2 border-slate-200 pl-2 break-words"
                >
                  <span className="font-mono">{it.id ?? "no id"}</span> ·{" "}
                  {it.severity ?? "no severity"} ·{" "}
                  <span className="font-mono break-all">
                    {it.file ?? "no file"}
                    {it.line_hint ? `:${it.line_hint}` : ""}
                  </span>{" "}
                  · {dispositionWord(it.disposition)}
                  <div className="text-slate-700">
                    {it.description ?? "no description recorded"}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <p className="text-slate-600 mt-1">
            Findings file: <Sources review={review} links={f} onOpen={onOpen} />
          </p>
        </>
      )}
    </div>
  );
}

function SinceSection({
  review,
  onOpen,
}: {
  review: RunReview;
  onOpen: (id: string) => void;
}) {
  const since = phasesSince(review);
  return (
    <Section id="since" title="Since the last human checkpoint">
      <p className="text-sm text-slate-700">{lastCheckpointLine(review)}</p>
      <ol className="text-xs text-slate-700 mt-2 space-y-1">
        {review.checkpoints.map((c) => (
          <li key={c.id} id={checkpointAnchor(c.id)} data-checkpoint={c.id}>
            <span className="font-mono">{c.id}</span>
            {c.id === review.last_checkpoint ? " (last)" : ""} ·{" "}
            {formatAt(c.at)} · {c.text ?? "no text recorded"} ·{" "}
            <Sources review={review} links={c} onOpen={onOpen} />
          </li>
        ))}
      </ol>
      {since.length === 0 ? (
        <p className="text-sm text-slate-700 mt-3">
          No phase finished or stopped after it.
        </p>
      ) : (
        <ul className="mt-3 space-y-3">
          {since.map((p) => {
            const tests = phaseTestsGate(review, p);
            return (
              <li
                key={p.n ?? "?"}
                className="border-t border-slate-100 pt-2 min-w-0"
                data-since-phase={p.n ?? ""}
              >
                <p className="text-sm font-medium">
                  <a href={`#${phaseAnchor(p.n)}`} className="hover:underline">
                    Phase {p.n ?? "?"}: {p.title ?? "untitled"}
                  </a>{" "}
                  <span className="text-xs text-slate-600 font-normal">
                    — {phaseFinishLine(p)}
                  </span>
                </p>
                <p className="text-xs text-slate-700 mt-1">
                  Tests:{" "}
                  {tests ? (
                    <>
                      <GateBadge gate={tests} /> {recordedLine(tests)}
                    </>
                  ) : (
                    "no tests gate recorded"
                  )}
                </p>
                <div className="mt-1">
                  <ChangedFiles phase={p} />
                </div>
                <Findings review={review} phase={p} onOpen={onOpen} />
              </li>
            );
          })}
        </ul>
      )}
    </Section>
  );
}

function EvidenceSection({
  review,
  pane,
  onOpen,
}: {
  review: RunReview;
  pane: EvidencePane;
  onOpen: (id: string) => void;
}) {
  const selected =
    pane.state === "idle"
      ? null
      : pane.state === "text"
        ? pane.body.id
        : pane.id;
  return (
    <Section id={EVIDENCE_ANCHOR} title="Evidence">
      <p className="text-xs text-slate-600">{evidenceSummary(review)}</p>
      <ul className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-0.5 text-xs">
        {review.evidence.map((e) => (
          <li key={e.id} className="min-w-0 break-all">
            {e.exists ? (
              <button
                type="button"
                className={`text-left hover:underline break-all ${selected === e.id ? "font-semibold text-blue-900" : "text-blue-700"}`}
                onClick={() => onOpen(e.id)}
                data-evidence={e.id}
              >
                {e.label}
              </button>
            ) : (
              <span className="text-slate-600">{e.label} — file missing</span>
            )}
          </li>
        ))}
      </ul>
      <div className="mt-3" aria-live="polite">
        {pane.state === "loading" && (
          <p className="text-xs text-slate-600">
            Reading {evidenceLinkLabel(review, pane.id)}…
          </p>
        )}
        {pane.state === "error" && (
          <p className="text-xs text-rose-700">{pane.message}</p>
        )}
        {pane.state === "text" && (
          <div className="min-w-0">
            <p className="text-xs text-slate-700 font-mono break-all">
              {evidenceSizeLine(pane.body)}
            </p>
            <pre className="mt-1 max-h-[32rem] overflow-auto bg-slate-50 text-slate-800 border border-slate-200 rounded p-2 text-xs whitespace-pre-wrap break-all">
              {pane.body.text}
            </pre>
          </div>
        )}
      </div>
    </Section>
  );
}

export function ReviewNotFound({ runKey }: { runKey: string }) {
  return (
    <div className="space-y-4" data-review="not-found">
      <h1 className="text-2xl font-bold">Run not found</h1>
      <p className="text-sm text-slate-700">{notFoundLine(runKey)}</p>
      <Link href="/runs" className="text-sm text-blue-700 hover:underline">
        ← All runs
      </Link>
    </div>
  );
}

export default function RunReviewView({
  review,
  pane,
  onOpen,
  refreshError,
}: {
  review: RunReview;
  pane: EvidencePane;
  onOpen: (id: string) => void;
  refreshError?: string | null;
}) {
  const advisory = advisoryNote(review);
  const branch = review.staleness.branch;
  return (
    <div className="space-y-6 min-w-0" data-review="record">
      <div>
        <Link href="/runs" className="text-sm text-blue-700 hover:underline">
          ← All runs
        </Link>
        <h1 className="text-2xl font-bold mt-1 break-words">
          Review: {review.feature_id ?? "unknown feature"}
        </h1>
        <p className="text-sm text-slate-600 mt-1">
          run {review.key}
          {refreshError && (
            <span className="text-rose-700">
              {" "}
              · last refresh failed: {refreshError}
            </span>
          )}
        </p>
        <p className="text-sm text-slate-700 mt-2" data-enforcement>
          {ENFORCEMENT_NOTE}
        </p>
        {advisory && (
          <p className="text-sm text-amber-900 mt-1" data-advisory>
            {advisory}
          </p>
        )}
      </div>

      {review.notices.map((notice, i) => (
        <p
          key={i}
          className="bg-white rounded-lg border border-slate-200 p-4 text-sm text-amber-900 break-words"
          data-review="notice"
        >
          {notice}
        </p>
      ))}

      <Section id="where" title="Where the run is">
        <dl className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-1 text-sm">
          {headerRows(review).map((row) => (
            <div key={row.label} className="min-w-0">
              <dt className="text-xs text-slate-600">{row.label}</dt>
              <dd className="break-all">{row.value}</dd>
            </div>
          ))}
        </dl>
        <p className="text-sm text-slate-700 mt-3" data-staleness="status">
          {statusStalenessLine(review)}
        </p>
        <p
          className="text-sm text-slate-700 mt-1 break-words"
          data-staleness="branch"
        >
          {branchStalenessLine(review)}
        </p>
        {branch.commits_after.length > 0 && (
          <ul className="text-xs mt-1 space-y-0.5">
            {branch.commits_after.map((c) => (
              <li key={c.sha} className="font-mono break-all">
                {shortSha(c.sha)} {c.subject}
              </li>
            ))}
          </ul>
        )}
        {review.spec_reason && (
          <p className="text-xs text-slate-600 mt-1">{review.spec_reason}</p>
        )}
      </Section>

      <DecisionPanel review={review} onOpen={onOpen} />

      <SinceSection review={review} onOpen={onOpen} />

      <Section id="gates" title="Gates">
        <div className="space-y-4">
          {gatesByPhase(review).map((group) => (
            <div key={group.anchor} id={group.anchor} className="min-w-0">
              <h3 className="text-sm font-semibold">{group.title}</h3>
              <ul className="divide-y divide-slate-100">
                {group.gates.map((g) => (
                  <GateRow
                    key={g.id}
                    review={review}
                    gate={g}
                    onOpen={onOpen}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>

      <EvidenceSection review={review} pane={pane} onOpen={onOpen} />
    </div>
  );
}

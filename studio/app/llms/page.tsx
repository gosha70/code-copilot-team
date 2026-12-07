"use client";

// The LLMs tab (#400 FR-26, D14; slice S9, #567): the LLM catalog's targets
// and their states, the launch a target would make, the catalog's non-secret
// fields to edit, and the command to copy. Studio never starts a harness.

import Link from "next/link";
import { useState } from "react";
import { api, LlmCatalogView, LlmExplain, LlmField } from "@/lib/api";
import {
  editRefusal,
  editsFrom,
  entriesOf,
  fieldText,
  keyOf,
  launchCommand,
  llmsPhase,
  savedNote,
  stateKind,
} from "@/lib/llmsView";
import { Badge, Card, ErrorNote, Loading, useApi } from "@/components/ui";

function Targets({ view, onExplain }: { view: LlmCatalogView; onExplain: (h: string, t: string) => void }) {
  if (view.targets.length === 0) return <p className="text-sm text-slate-500">The catalog binds no llm to a harness yet.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-slate-500 border-b border-slate-200">
            <th className="py-2 pr-4">Target</th>
            <th className="py-2 pr-4">Harness</th>
            <th className="py-2 pr-4">Model</th>
            <th className="py-2 pr-4">Endpoint</th>
            <th className="py-2 pr-4">Credential</th>
            <th className="py-2 pr-4">Launch</th>
            <th className="py-2 pr-4">Command</th>
            <th className="py-2" />
          </tr>
        </thead>
        <tbody>
          {view.targets.map((t) => (
            <tr key={`${t.harness}:${t.target}`} className="border-b border-slate-100 align-top">
              <td className="py-2 pr-4 font-mono text-xs">{t.target}</td>
              <td className="py-2 pr-4">{t.harness}</td>
              <td className="py-2 pr-4 font-mono text-xs">{t.model}</td>
              <td className="py-2 pr-4 font-mono text-xs">{t.endpoint ?? "its own login"}</td>
              <td className="py-2 pr-4 font-mono text-xs">{t.credential?.name ?? "—"}</td>
              <td className="py-2 pr-4">
                <Badge kind={stateKind(t.launch_state)}>{t.launch_state}</Badge>
                {t.launch_reason && <div className="text-xs text-slate-500 mt-1">{t.launch_reason}</div>}
              </td>
              <td className="py-2 pr-4">
                <code className="text-xs bg-slate-100 px-1 rounded select-all">{launchCommand(t.harness, t.target)}</code>
              </td>
              <td className="py-2">
                <button className="text-xs text-blue-700 hover:underline" onClick={() => onExplain(t.harness, t.target)}>
                  Explain
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Explained({ plan }: { plan: LlmExplain }) {
  return (
    <div className="space-y-2 text-sm">
      {plan.refusal && (
        <p className="text-rose-700">
          A launch would be refused: {plan.refusal.state}, {plan.refusal.reason}
        </p>
      )}
      <p>
        Runs <code className="bg-slate-100 px-1 rounded">{plan.executable}</code>
        {plan.identity && (
          <>
            {" "}on {plan.identity.model}, {plan.identity.endpoint ?? `${plan.identity.provider}'s own login`}
          </>
        )}
      </p>
      {plan.argv.length > 0 && (
        <pre className="text-xs bg-slate-50 border border-slate-200 rounded p-3 overflow-x-auto">{plan.argv.join("\n")}</pre>
      )}
      <p className="text-xs text-slate-600">
        Sets: {plan.env_names.length ? plan.env_names.map((e) => e.name).join(", ") : "nothing"} · Removes:{" "}
        {plan.env_clear.length ? plan.env_clear.join(", ") : "nothing"}
      </p>
    </div>
  );
}

function Editor({ view, onSaved }: { view: LlmCatalogView; onSaved: () => void }) {
  const [form, setForm] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string; violations: string[] } | null>(null);
  const edits = editsFrom(view.fields, form);
  const value = (f: LlmField) => (f.path in form ? form[f.path] : fieldText(f));
  const save = async () => {
    if (!view.sha256 || edits.length === 0) return;
    setBusy(true);
    const out = await api.llmEdit(view.sha256, edits);
    setBusy(false);
    if (out.status === 200) {
      setForm({});
      setNote({ ok: true, text: savedNote(edits.length, out.result?.affected ?? []), violations: [] });
      onSaved();
    } else {
      setNote({ ok: false, text: editRefusal(out.status, out.message), violations: out.result?.violations ?? [] });
    }
  };
  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-500">
        Names, models and their descriptions, and a binding&apos;s tuning keys. Endpoints, credentials, a provider&apos;s
        kind and what a binding uses are edited by hand in <code>{view.catalog}</code>. A save is checked by{" "}
        <code>cct llm validate</code> first, changes only the edited lines and keeps every comment.
      </p>
      {entriesOf(view.fields).map((entry) => (
        <div key={entry.entry}>
          <h4 className="text-xs font-semibold text-slate-600 mb-1">
            {entry.table}.<span className="font-mono">{entry.id}</span>
          </h4>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {entry.fields.map((f) => (
              <label key={f.path} className="text-xs text-slate-600 flex items-center gap-2">
                <span className="w-40 font-mono">{keyOf(f)}{f.required ? " *" : ""}</span>
                <input
                  className="flex-1 border border-slate-300 rounded px-2 py-1 font-mono text-xs"
                  value={value(f)}
                  placeholder={f.choices ? f.choices.join(", ") : f.type === "boolean" ? "true or false" : "not set"}
                  onChange={(e) => setForm({ ...form, [f.path]: e.target.value })}
                />
              </label>
            ))}
          </div>
        </div>
      ))}
      <div className="flex items-center gap-3">
        <button
          className="px-3 py-1 rounded bg-blue-600 text-white text-sm disabled:opacity-50"
          disabled={busy || edits.length === 0}
          onClick={save}
        >
          {busy ? "Saving…" : `Save ${edits.length || ""}`.trim()}
        </button>
        {note && <span className={`text-sm ${note.ok ? "text-green-700" : "text-rose-700"}`}>{note.text}</span>}
      </div>
      {note && note.violations.length > 0 && (
        <pre className="text-xs bg-rose-50 border border-rose-200 rounded p-3 whitespace-pre-wrap">{note.violations.join("\n")}</pre>
      )}
    </div>
  );
}

export default function LlmsPage() {
  const [version, setVersion] = useState(0);
  const { data, error, loading } = useApi(() => api.llmCatalog(), [version]);
  const [plan, setPlan] = useState<{ title: string; plan: LlmExplain | null; error: string | null } | null>(null);
  const explain = async (harness: string, target: string) => {
    setPlan({ title: `${target} on ${harness}`, plan: null, error: null });
    const out = await api.llmExplain(harness, target);
    setPlan({ title: `${target} on ${harness}`, plan: out.ok ? out.report : null, error: out.ok ? null : out.message });
  };
  if (loading && !data) return <Loading />;
  if (error || !data) return <ErrorNote error={error || "no data"} />;
  const phase = llmsPhase(data);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">LLMs</h1>
        <p className="text-sm text-slate-600">
          The targets <code>--llm</code> accepts, from the LLM catalog: their states, what a launch would do, and the
          command to start one.
        </p>
        <p className="text-xs text-slate-500 mt-1">
          Studio never starts a harness: copy the command and run it in your terminal.{" "}
          <Link href="/learn/docs--llm-catalog" className="text-blue-700 hover:underline">
            How the catalog works →
          </Link>
        </p>
      </div>
      {phase.kind === "absent" ? (
        <Card title="No catalog">
          <div className="space-y-2 text-sm text-slate-600">
            <p>
              There is no LLM catalog at <code className="bg-slate-100 px-1 rounded">{phase.catalog}</code>. From the
              repository root:
            </p>
            <pre className="text-xs bg-slate-50 border border-slate-200 rounded p-3 overflow-x-auto">
              {`cp shared/templates/llm/llms.toml.example ${phase.catalog}\n./scripts/cct llm validate`}
            </pre>
          </div>
        </Card>
      ) : phase.kind === "error" ? (
        <Card title="The catalog cannot be used">
          <pre className="text-xs bg-rose-50 border border-rose-200 rounded p-3 whitespace-pre-wrap">{phase.error}</pre>
          <p className="text-xs text-slate-500 mt-2">
            Run <code>./scripts/cct llm validate</code> for every violation, by line.
          </p>
        </Card>
      ) : (
        <>
          <Card title="Targets">
            <Targets view={data} onExplain={explain} />
            <p className="text-xs text-slate-500 mt-3">
              States as Studio&apos;s server sees them: a credential counts as set when its variable is set in
              Studio&apos;s environment. A launch checks again in its own shell.
            </p>
          </Card>
          {plan && (
            <Card title={`Explained: ${plan.title}`}>
              {plan.error ? (
                <p className="text-sm text-rose-700">{plan.error}</p>
              ) : plan.plan ? (
                <Explained plan={plan.plan} />
              ) : (
                <p className="text-sm text-slate-500">Explaining…</p>
              )}
            </Card>
          )}
          <Card title="Edit the catalog">
            <Editor view={data} onSaved={() => setVersion((v) => v + 1)} />
          </Card>
        </>
      )}
    </div>
  );
}

// The LLMs tab's view logic (#400 FR-26, D14; slice S9, #567): what the
// page shows for each state of the catalog, the fields grouped by entry,
// the edits a form makes, and the id-only command to copy. Pure functions,
// so states-check.mjs runs them without a browser.
import type { LlmCatalogView, LlmEditAffected, LlmField } from "@/lib/api";

export type LlmsPhase =
  | { kind: "absent"; catalog: string | null }
  | { kind: "error"; catalog: string | null; error: string }
  | { kind: "ready"; catalog: string | null };

/** No catalog is a normal state; one the CLI cannot read is an error. */
export function llmsPhase(view: LlmCatalogView): LlmsPhase {
  if (!view.exists) return { kind: "absent", catalog: view.catalog };
  if (view.error) return { kind: "error", catalog: view.catalog, error: view.error };
  return { kind: "ready", catalog: view.catalog };
}

/** The id-only command a person runs; Studio never starts a harness. */
export function launchCommand(harness: string, target: string): string {
  return `cct harness start ${harness} --llm ${target}`;
}

export interface LlmEntry {
  /** "providers.p", "llms.m", "bindings.b" */
  entry: string;
  table: string;
  id: string;
  fields: LlmField[];
}

/** The fields, grouped by the entry they belong to, in catalog order. */
export function entriesOf(fields: LlmField[]): LlmEntry[] {
  const out: LlmEntry[] = [];
  for (const f of fields) {
    const entry = f.path.slice(0, f.path.lastIndexOf("."));
    const [table, id] = [entry.slice(0, entry.indexOf(".")), entry.slice(entry.indexOf(".") + 1)];
    const last = out[out.length - 1];
    if (last && last.entry === entry) last.fields.push(f);
    else out.push({ entry, table, id, fields: [f] });
  }
  return out;
}

/** A field's key, the last part of its path. */
export function keyOf(field: LlmField): string {
  return field.path.slice(field.path.lastIndexOf(".") + 1);
}

/** A field's current value as the form shows it: "" when it is not set. */
export function fieldText(field: LlmField): string {
  const v = field.value;
  if (v === null || v === undefined) return "";
  if (Array.isArray(v)) return v.join(",");
  return String(v);
}

/** The edits a form makes: the fields whose text changed, an emptied
 *  optional field as a removal (null). A required field left empty is
 *  not an edit; cct llm edit would refuse it. */
export function editsFrom(
  fields: LlmField[],
  form: Record<string, string>,
): { path: string; value: string | null }[] {
  const edits: { path: string; value: string | null }[] = [];
  for (const f of fields) {
    if (!(f.path in form)) continue;
    const next = form[f.path].trim();
    if (next === fieldText(f)) continue;
    if (next === "") {
      if (!f.required) edits.push({ path: f.path, value: null });
      continue;
    }
    edits.push({ path: f.path, value: next });
  }
  return edits;
}

/** The badge a launch state wears (ui.tsx's colours): supported green,
 *  incompatible or unsupported rose, unavailable amber, unverified slate. */
export function stateKind(state: string | null | undefined): string {
  switch (state) {
    case "supported":
      return "valid";
    case "incompatible":
    case "unsupported":
      return "invalid_evidence";
    case "unavailable":
      return "stale";
    default:
      return "unverified";
  }
}

/** What a save's refusal says, by the status the API answered. A 409 is the
 * command line's own refusal, in its own words: the catalog changed since
 * this page read it (reload, and edit again), or it cannot be replaced at
 * all, a symlinked catalog for one, which no reload mends (S9 review). */
export function editRefusal(status: number, message: string): string {
  if (status === 409 || status === 422) return `Nothing was written: ${message}`;
  if (status === 0) return `The Studio API could not be reached: ${message}`;
  return message;
}

/** What a save says: how many fields, and each target the edit changed,
 * which must pass a test again before it launches; one whose launch
 * identity changed keeps no resumable session (S9 review). */
export function savedNote(fields: number, affected: LlmEditAffected[]): string {
  const saved = `Saved ${fields} field${fields === 1 ? "" : "s"}.`;
  if (affected.length === 0) return saved;
  const named = (a: LlmEditAffected) => `${a.target} on ${a.harness}`;
  const lost = affected.filter((a) => a.changed.includes("launch_identity")).map(named);
  return (
    `${saved} Test again before launching: ${affected.map(named).join(", ")}.` +
    (lost.length ? ` Sessions started before this edit on ${lost.join(", ")} will not resume.` : "")
  );
}

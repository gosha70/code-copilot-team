// build-content.mjs — stage the repository's documentation for Starlight.
//
// The repository is the single source of documentation, and the Studio's Learn
// tab serves it through scripts/session_analytics/config_data/learn-sections.json.
// The site reads the SAME registry and stages those files into
// site/src/content/docs/, which is gitignored: a build artifact, never a second
// tracked copy to drift.
//
// While staging, every repo-relative link is rewritten:
//   - to another staged document  -> the site route
//   - to any other repo file      -> a GitHub blob URL on the default branch
//   - to an image under docs/images -> a file copied into site/public/images
// A link that cannot be resolved fails the build rather than shipping a 404.
//
// Code is left alone: a link target or an <img> source inside a fenced block
// or a code span is an example, staged exactly as written and never resolved
// (#629). A fence opens on a run of three or more backticks or tildes (after
// any block-quote markers, indentation and list markers) and closes on a line
// holding only a run of the same character, at least as long. One that leaves
// its block quote or, in a list, its indentation before closing, or reaches
// the end of the document, is not a fence: a wrong skip would hide a dead
// link, so doubt goes to "not code". A code span pairs runs of exactly the
// same number of backticks within one block. It does not cross a blank line,
// a fence line, a change of block-quote depth, a heading or its underline, a
// thematic break, a list item or a table row, nor an unescaped pipe inside
// such a row. An indented code block is not recognised.
//
// With --check the same step runs, and fails on the same errors, but deletes
// and writes nothing, so runs in one checkout cannot disturb each other or a
// site preview. scripts/check-doc-accuracy.sh runs it that way.
import * as fs from "node:fs/promises";
import { existsSync } from "node:fs";
import { dirname, join, relative, resolve, basename, extname } from "node:path";
import { fileURLToPath } from "node:url";

const CHECK = process.argv.includes("--check");
const { readFile, readdir } = fs;
const skip = async () => {};
const { rm, mkdir, writeFile, copyFile } = CHECK
  // A file the step copies is still read, so that a missing one fails here too.
  ? { rm: skip, mkdir: skip, writeFile: skip, copyFile: (from) => readFile(from) }
  : fs;

const SITE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(SITE, "..");
const REGISTRY = join(REPO, "scripts/session_analytics/config_data/learn-sections.json");
const OUT = join(SITE, "src/content/docs");
const PUBLIC_IMAGES = join(SITE, "public/images");

const registry = JSON.parse(await readFile(REGISTRY, "utf8"));
const BLOB = `${registry.repo_url}/blob/${registry.repo_branch}`;
// A project site is served under /<repo>/, so a root-relative link written
// into markdown must carry that prefix — Astro does not add it to link
// targets inside content. SITE_BASE lets a fork or custom domain build at /.
const BASE = (process.env.SITE_BASE ?? `/${registry.repo_url.split("/").pop()}`).replace(/\/$/, "");
// The registry marks each section's kind. "doc" sections are documentation and
// belong on the site — including the three that are declared as globs
// (adapters/claude-code/docs, adapters/pi/docs, shared/docs), which an earlier
// version silently dropped. Skills, agents and wiki pages are instruction files
// the Studio serves; they stay off the site, and site-data records that choice
// rather than leaving it implicit.
const SITE_KINDS = ["doc"];

/** Registry path -> site slug. docs/foo.md -> foo; README.md -> index. */
function slugFor(rel) {
  if (rel === "README.md") return "index";
  const withoutExt = rel.replace(/\.md$/, "");
  if (withoutExt === "docs/README") return "documentation";
  // Keep the adapter and shared guides in named folders rather than flattening
  // them into adapters-claude-code-docs-hooks-guide.
  const adapter = withoutExt.match(/^adapters\/([^/]+)\/docs\/(.+)$/);
  if (adapter) return `${adapter[1]}/${adapter[2]}`.toLowerCase();
  const shared = withoutExt.match(/^shared\/docs\/(.+)$/);
  if (shared) return `shared/${shared[1]}`.toLowerCase();
  return withoutExt.replace(/^docs\//, "").replace(/\//g, "-").toLowerCase();
}

/** A page title is text, not markup: an H1 may carry bold, code spans or
 *  links, and the sidebar showed one as "**🎛️ Claude Code Setup Cookbook**".
 *  Emphasis and backticks are stripped; a link keeps its text. */
function plainText(text) {
  return text
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__)(.+?)\1/g, "$2")
    .replace(/(^|\s)([*_])(\S(?:.*?\S)?)\2(?=\s|$)/g, "$1$3")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

/** The match of the page's own H1, or undefined: the first "# " line outside
 *  code. Inside code such a line is a shell comment, say, and stays. */
function findH1(text) {
  const ranges = codeRanges(text);
  return [...text.matchAll(/^#\s+.*$/gm)].find((m) => !inCode(ranges, m.index));
}

function titleFrom(rel, h1) {
  // The home page is the site, not a document called "README".
  if (rel === "README.md") return "Code Copilot Team";
  if (registry.titles?.[rel]) return plainText(registry.titles[rel]);
  return h1 ? plainText(h1[0].slice(1)) : basename(rel, ".md");
}

/** Expand a registry glob. Only "<dir>/*.<ext>" is supported — an unknown
 *  shape is an error, never a silently empty section. */
async function expand(pattern) {
  const match = pattern.match(/^(.*)\/\*\.([A-Za-z0-9]+)$/);
  if (!match) {
    console.error(`[ERROR] unsupported glob in the Learn registry: ${pattern}`);
    process.exit(1);
  }
  const [, dir, ext] = match;
  if (!existsSync(join(REPO, dir))) {
    console.error(`[ERROR] the registry globs a directory that does not exist: ${dir}`);
    process.exit(1);
  }
  const deny = registry.deny_prefixes || [];
  const found = (await readdir(join(REPO, dir)))
    .filter((f) => f.endsWith(`.${ext}`))
    .map((f) => `${dir}/${f}`)
    .filter((rel) => !deny.some((p) => rel.startsWith(p)))
    .sort();
  if (!found.length) {
    console.error(`[ERROR] the registry glob ${pattern} matched nothing`);
    process.exit(1);
  }
  return found;
}

const sections = [];
for (const section of registry.sections || []) {
  if (!SITE_KINDS.includes(section.kind)) continue;
  const paths = [...(section.paths || [])];
  for (const pattern of section.globs || []) paths.push(...(await expand(pattern)));
  if (paths.length) sections.push({ ...section, paths });
}
if (!sections.length) {
  console.error("[ERROR] the Learn registry yielded no documents — nothing to stage");
  process.exit(1);
}

const staged = new Map(); // repo-relative path -> { slug, title, section }
for (const section of sections) {
  for (const rel of section.paths) {
    if (!existsSync(join(REPO, rel))) {
      console.error(`[ERROR] the registry lists a file that does not exist: ${rel}`);
      process.exit(1);
    }
    if (!staged.has(rel)) staged.set(rel, { slug: slugFor(rel), section: section.title });
  }
}

await rm(OUT, { recursive: true, force: true });
await mkdir(OUT, { recursive: true });
await mkdir(PUBLIC_IMAGES, { recursive: true });
for (const image of await readdir(join(REPO, registry.image_dir))) {
  if ([".png", ".jpg", ".jpeg", ".svg", ".gif", ".webp"].includes(extname(image).toLowerCase())) {
    await copyFile(join(REPO, registry.image_dir, image), join(PUBLIC_IMAGES, image));
  }
}

// llms.txt (experimental, #214 Phase 6.1) is generated at the repo root by
// scripts/generate-llms-txt.sh; the site only serves that file, at its base.
await copyFile(join(REPO, "llms.txt"), join(SITE, "public/llms.txt"));

let unresolved = 0;
function rewrite(target, fromRel) {
  if (/^(https?:|mailto:|#)/.test(target)) return target;
  const [path, hash = ""] = target.split("#");
  const anchor = hash ? `#${hash}` : "";
  if (!path) return target;
  // Resolve relative to the file's own directory, as markdown does.
  const abs = resolve(REPO, dirname(fromRel), path);
  const rel = relative(REPO, abs);
  if (rel.startsWith("..")) return target; // outside the repo; leave alone
  if (staged.has(rel)) {
    const slug = staged.get(rel).slug;
    return slug === "index" ? `${BASE}/${anchor}` : `${BASE}/${slug}/${anchor}`;
  }
  if (rel.startsWith(registry.image_dir + "/")) return `${BASE}/images/${basename(rel)}${anchor}`;
  // The step deletes OUT first; --check does not, so a page left there by an
  // earlier run must not count as a file of the repository.
  const leftover = CHECK && !relative(OUT, abs).startsWith("..");
  if (leftover || !existsSync(abs)) {
    console.error(`[ERROR] ${fromRel} links to ${rel}, which does not exist`);
    unresolved += 1;
    return target;
  }
  return `${BLOB}/${rel}${anchor}`; // a real file with no page: send them to GitHub
}

const QUOTE_MARKER = /^[ \t]*>[ \t]?/;
const LIST_MARKER = /^[ \t]*(?:[-*+]|\d{1,9}[.)])(?:[ \t]+|$)/;
const HEADING = /^ {0,3}#{1,6}(?:[ \t]|$)/;
const RULE = /^ {0,3}(?:=+|-+|\*{3,}|_{3,})[ \t]*$/; // a heading's underline or a thematic break
const TABLE_ROW = /^[ \t]*\|/;
const FENCE_RUN = /^(`{3,}|~{3,})/;

/** Strip at most `max` block-quote markers; how many there were, and where
 *  the rest of the line starts. */
function quotePrefix(line, max = Infinity) {
  let pos = 0;
  let depth = 0;
  for (let m; depth < max && (m = QUOTE_MARKER.exec(line.slice(pos))); depth += 1) pos += m[0].length;
  return { depth, pos };
}

/** The fence a line opens, or null. Its indent is counted from the end of the
 *  last block-quote marker, as the indent of the lines inside it is. */
function fenceOpening(line) {
  let pos = 0;
  let depth = 0;
  let base = 0;
  for (let m; ; ) {
    const rest = line.slice(pos);
    if ((m = QUOTE_MARKER.exec(rest))) {
      pos += m[0].length;
      depth += 1;
      base = pos;
    } else if ((m = LIST_MARKER.exec(rest))) {
      pos += m[0].length;
    } else break;
  }
  pos += /^[ \t]*/.exec(line.slice(pos))[0].length;
  const run = FENCE_RUN.exec(line.slice(pos));
  if (!run) return null;
  const char = run[1][0];
  if (char === "`" && line.slice(pos + run[1].length).includes("`")) return null;
  return { char, len: run[1].length, depth, indent: pos - base };
}

/** The index of the line that closes the fence opened on lines[at], or -1
 *  when the fence ends unclosed. A nested fence ends where the indentation of
 *  its list item does. Any other may hold lines indented less than itself, and
 *  a run indented by four or more is content, not its closing line. */
function fenceClose(lines, at, open, nested) {
  // open.char is "`" or "~" (FENCE_RUN), neither special in a RegExp, so the
  // run is the opener's own character and needs no escape.
  const closing = new RegExp(`^${nested ? "[ \\t]*" : " {0,3}"}${open.char}{${open.len},}\\s*$`);
  for (let i = at + 1; i < lines.length; i++) {
    const q = quotePrefix(lines[i], open.depth);
    if (q.depth < open.depth) return -1;
    const rest = lines[i].slice(q.pos);
    if (closing.test(rest)) return i;
    if (nested && rest.trim() !== "" && /^[ \t]*/.exec(rest)[0].length < open.indent) return -1;
  }
  return -1;
}

/** Push the code spans of text[start, end) onto ranges. */
function codeSpans(text, start, end, ranges) {
  // An escaped backslash or backtick, a span, or a run with no partner.
  const token = /\\[\\`]|(`+)(?!`)[\s\S]*?[^`]\1(?!`)|`+/g;
  for (const m of text.slice(start, end).matchAll(token)) {
    if (m[1]) ranges.push([start + m.index, start + m.index + m[0].length]);
  }
}

/** The [start, end) offsets of every fenced block and code span in text. */
function codeRanges(text) {
  const lines = text.split("\n");
  const offsets = [];
  for (let i = 0, at = 0; i < lines.length; at += lines[i].length + 1, i++) offsets.push(at);
  const ranges = [];
  let block = null; // [start, end) of the lines a code span may cross
  let blockDepth = 0;
  let inList = false; // until an unindented line starts a new block
  const flush = () => {
    if (block) codeSpans(text, block[0], block[1], ranges);
    block = null;
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const start = offsets[i];
    const end = start + line.length;
    const q = quotePrefix(line);
    const rest = line.slice(q.pos);
    if (LIST_MARKER.test(rest)) inList = true;
    else if (!block && /^\S/.test(rest)) inList = false;
    const open = fenceOpening(line);
    const nested = inList || /^(?: {4}| *\t)/.test(rest);
    const close = open ? fenceClose(lines, i, open, nested) : -1;
    if (close >= 0) {
      flush();
      ranges.push([start, offsets[close] + lines[close].length]);
      i = close;
      continue;
    }
    if (open) {
      flush(); // an unclosed fence: its run must not pair as a code span
      continue;
    }
    if (rest.trim() === "") {
      flush();
      continue;
    }
    const alone = HEADING.test(rest) || RULE.test(rest);
    if (TABLE_ROW.test(rest)) {
      flush();
      // Each cell is its own block: a span does not cross an unescaped pipe.
      let cell = start;
      for (let k = start + q.pos, slashes = 0; k < end; k++) {
        if (text[k] === "|" && slashes % 2 === 0) {
          codeSpans(text, cell, k, ranges);
          cell = k + 1;
        }
        slashes = text[k] === "\\" ? slashes + 1 : 0;
      }
      codeSpans(text, cell, end, ranges);
      continue;
    }
    if (block && (q.depth !== blockDepth || alone || LIST_MARKER.test(rest))) flush();
    if (block) block[1] = end;
    else block = [start, end];
    blockDepth = q.depth;
    if (alone) flush(); // it is one line
  }
  flush();
  return ranges;
}

const inCode = (ranges, at) => ranges.some(([a, b]) => at >= a && at < b);

/** text.replace(pattern, fn), leaving alone a match whose captured group
 *  starts inside code. The pattern carries the "dg" flags. */
function replaceOutsideCode(text, pattern, fn) {
  const ranges = codeRanges(text);
  let out = "";
  let last = 0;
  for (const m of text.matchAll(pattern)) {
    if (inCode(ranges, m.indices[1][0])) continue;
    out += text.slice(last, m.index) + fn(m[0], m[1]);
    last = m.index + m[0].length;
  }
  return out + text.slice(last);
}

for (const [rel, meta] of staged) {
  const body = await readFile(join(REPO, rel), "utf8");
  // Starlight renders the title itself; strip the page's own H1, in either
  // markdown or the HTML form the README uses for its logo block, or every
  // page shows its name twice.
  let content = body.replace(/^<h1>[\s\S]*?<\/h1>/, "");
  const h1 = findH1(content);
  const title = titleFrom(rel, h1);
  if (h1) content = content.slice(0, h1.index) + content.slice(h1.index + h1[0].length);
  // Code ranges are offsets into the text each rewrite runs on, so the second
  // rewrite finds them again after the first has changed lengths.
  content = replaceOutsideCode(content, /\]\(([^)\s]+)\)/dg, (m, t) => `](${rewrite(t, rel)})`);
  content = replaceOutsideCode(content, /<img\s+[^>]*src="([^"]+)"[^>]*>/dg, (m, src) =>
    src.startsWith("/docs/images/") ? m.replace(src, `${BASE}/images/${basename(src)}`) : m);
  const frontmatter = [
    "---",
    `title: ${JSON.stringify(title)}`,
    `editUrl: ${JSON.stringify(`${BLOB}/${rel}`)}`,
    "---",
    "",
  ].join("\n");
  meta.title = title;                               // the sidebar reads it back
  const file = join(OUT, `${meta.slug}.md`);
  await mkdir(dirname(file), { recursive: true });
  await writeFile(file, frontmatter + content.trimStart(), "utf8");
}

// Values the site's own components need at render time, written into the
// project root: a component that read the registry with readFileSync broke
// once Astro bundled it, because import.meta.url no longer pointed at the
// source file.
await writeFile(
  join(SITE, "site-data.generated.json"),
  JSON.stringify(
    {
      branch: registry.repo_branch,
      repoUrl: registry.repo_url,
      releasesUrl: `${registry.repo_url}/releases`,
      documentCount: staged.size,
      // The manifest is the contract between the builder and check-site.mjs.
      // Recomputing slugs there let the checker inherit the builder's blind
      // spot: both skipped the glob sections and both called it clean.
      documents: [...staged].map(([rel, meta]) => ({ path: rel, slug: meta.slug, section: meta.section })),
      excludedKinds: (registry.sections || [])
        .filter((s) => !SITE_KINDS.includes(s.kind))
        .map((s) => ({ id: s.id, kind: s.kind, title: s.title })),
    },
    null,
    2,
  ) + "\n",
  "utf8",
);

// The sidebar is the registry's own grouping, so the site, the landing page
// and the Studio present the documentation in the same order.
const sidebar = sections.map((s) => ({
  label: s.title,
  // Starlight prefixes the base itself for sidebar links, so these stay bare.
  items: s.paths.map((rel) => {
    const slug = slugFor(rel);
    return { label: staged.get(rel)?.title ?? rel, link: slug === "index" ? "/" : `/${slug}/` };
  }),
}));
await writeFile(join(SITE, "sidebar.generated.json"), JSON.stringify(sidebar, null, 2) + "\n", "utf8");

if (unresolved) {
  console.error(`[ERROR] ${unresolved} unresolved link(s) — refusing to build a site with dead links`);
  process.exit(1);
}
console.log(`[OK] ${CHECK ? "checked" : "staged"} ${staged.size} documents in ${sections.length} sections`);

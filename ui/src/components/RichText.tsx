import { MatrixBlock, parseMatrices } from "./Matrix";
import { createContext, Fragment, useContext, type ReactNode } from "react";
import { CodeBlock } from "../teach/code";
import { MermaidView } from "../teach/Mermaid";
import { QuizBlock } from "../teach/Quiz";
import { WebImages } from "./WebImages";

// Safe rendering of XENIO's answers (and of anything that came from outside: web pages, mail, reports). The text is
// turned into React elements - never into HTML - so markup in it shows as text and cannot run. Only http(s) links
// become links, and they open in a new tab without a referrer.

const INLINE = /((?<![\w$])\$(?=[^\s$\d\\]|\d*[A-Za-z\\])[^$\n]*?[^\s$]\$(?![\d\w])|\*\*[^*\n]+\*\*|(?<![\w*])\*(?=[^\s*])[^*\n]*?[^\s*]\*(?![\w*])|`[^`\n]+`|https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;

// Fences with no real language: a picture block can arrive in one of these.
const PLAIN_FENCES = new Set(["", "text", "plain", "plaintext", "txt", "md", "markdown"]);
// Labels a model puts on a block of values (2026-12-07: a "grid" block showed as a terminal). Never a programming
// language: lines of assembly ("mov eax, 1") are rows of short words too.
const MATRIX_LABELS = new Set(["", "text", "plain", "plaintext", "txt", "matrix", "matrices", "grid", "table", "state", "bytes", "hex",
  "array", "data", "math", "output", "values", "block", "key", "aes", "des", "board", "layout"]);

// Labels a model puts on a block of formulas (2026-12-09: chemical equations showed as a "text" terminal with a Copy button).
const MATH_FENCES = new Set(["math", "latex", "tex", "katex", "chem", "chemistry", "equation", "equations", "formula", "formulas", "reaction", "reactions"]);
const EQUATION_SIGN = /→|⟶|⇌|⇒|↔|->|<->|=|\\(?:rightarrow|to|longrightarrow|rightleftharpoons|xrightarrow)/;
const CODE_LIKE = /[;{}]\s*$|^\s*(?:def|return|for|while|if|else|int|long|class|print|let|const|var|function|import|#include|public|private)\b|==|!=|\+\+|\(\s*\)/;

/** Lines that are all equations, not code: chemistry and maths written in a plain fence. */
export function isEquations(body: string): boolean {
  const lines = body.split("\n").map((l) => l.trim()).filter(Boolean);
  return lines.length > 0 && lines.length <= 12 && lines.every((l) => l.length <= 160 && EQUATION_SIGN.test(l) && !CODE_LIKE.test(l));
}

/** A chemical equation written with plain digits (CFCl3 -> CFCl2 + Cl): the digits after an element or a bracket are subscripts; a leading
 *  coefficient (the 2 in 2O2) stays as it is. Only lines with an arrow and no "=" are taken for chemistry. */
function chemistry(line: string): string {
  if (!/→|⇌|⟶/.test(line) || line.includes("=")) return line;
  return line.replace(/(?<=[A-Z][a-z]?|[)\]])(\d+)/g, (d: string, _x: string, at: number, all: string) => (/[_^{]/.test(all[at - 1] ?? "") ? d : `_{${d}}`));
}

function equationBlock(body: string, key: number): ReactNode {
  const lines = body.split("\n").map((l) => l.trim()).filter(Boolean)
    .map((l) => l.replace(/^\$\$|\$\$$|^\\\[|\\\]$/g, "").trim()).filter(Boolean)
    .map((l) => chemistry(l.replace(/\\ce\{((?:[^{}]|\{[^{}]*\})*)\}/g, "$1").replace(/<->|<=>/g, "⇌").replace(/->/g, "→")));
  return <div key={`b${key}`} className="rich__equations" role="math" aria-label={lines.join("; ")}>{lines.map((l, i) => <div key={i}>{formula(l, `e${i}`)}</div>)}</div>;
}

export function safeUrl(raw: string): string | null {
  try {
    const url = new URL(raw);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}

const SYMBOLS: Record<string, string> = { rightarrow: "→", to: "→", leftarrow: "←", leftrightarrow: "↔", Rightarrow: "⇒", times: "×", cdot: "·", div: "÷", pm: "±", le: "≤", leq: "≤", ge: "≥", geq: "≥", ne: "≠", neq: "≠", approx: "≈", infty: "∞", pi: "π", theta: "θ", alpha: "α", beta: "β", gamma: "γ", delta: "δ", Delta: "Δ", lambda: "λ", mu: "μ", sigma: "σ", omega: "ω", sum: "Σ", sqrt: "√", degree: "°", circ: "°" };

/** A formula a model wrote in LaTeX, as readable text: subscripts, superscripts and symbols. Only ever text: nothing in it can run. */
function formula(source: string, key: string): ReactNode {
  const text = source
    .replace(/\\xrightarrow\{\\text\{([^}]*)\}\}/g, " →($1) ").replace(/\\xrightarrow\{([^}]*)\}/g, " →($1) ")
    .replace(/\\frac\{([^}]*)\}\{([^}]*)\}/g, "($1)/($2)").replace(/\\(?:text|mathrm|mathbf)\{([^}]*)\}/g, "$1")
    .replace(/\\([A-Za-z]+)/g, (whole, name: string) => SYMBOLS[name] ?? whole).replace(/\\[ ,;!]/g, " ");
  const parts = text.split(/([_^](?:\{[^}]*\}|[A-Za-z0-9+\-]))/).filter(Boolean);
  return (
    <span key={key} className="rich__formula">
      {parts.map((part, i) => {
        const mark = /^[_^]/.test(part) ? part[0] : "";
        if (!mark) return <Fragment key={i}>{part}</Fragment>;
        const body = part.slice(1).replace(/^\{|\}$/g, "");
        return mark === "_" ? <sub key={i}>{body}</sub> : <sup key={i}>{body}</sup>;
      })}
    </span>
  );
}

function inline(text: string, key: string): ReactNode[] {
  return text.split(INLINE).filter(Boolean).map((part, i) => {
    const k = `${key}-${i}`;
    if (part.length > 2 && part.startsWith("$") && part.endsWith("$")) return formula(part.slice(1, -1), k);
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={k}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={k}>{part.slice(1, -1)}</code>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={k}>{part.slice(1, -1)}</em>;
    if (/^https?:\/\//.test(part)) {
      const url = safeUrl(part);
      return url ? <a key={k} href={url} target="_blank" rel="noopener noreferrer">{part}</a> : <Fragment key={k}>{part}</Fragment>;
    }
    return <Fragment key={k}>{part}</Fragment>;
  });
}

/** One line of a lesson, with its **bold**, *emphasis* and `code` shown instead of its asterisks. */
export function Inline({ text }: { text?: string | null }) {
  return <>{inline(text ?? "", "i")}</>;
}

const HEADING = /^(#{1,6})\s+(.*\S)\s*$/;
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
const QUOTE = /^\s*>\s?/;
const TABLE_RULE = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const LIST = /^\s*(?:[-*•]|\d+[.)])\s+/;

function cellsOf(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function tableBlock(head: string[], rows: string[][], key: number) {
  return (
    <div key={`b${key}`} className="compare-wrap"><table className="compare">
      <thead><tr>{head.map((cell, n) => <th key={n} scope="col">{inline(cell, `t${key}-${n}`)}</th>)}</tr></thead>
      <tbody>{rows.map((row, r) => <tr key={r}>{row.map((cell, n) => (n === 0 ? <th key={n} scope="row">{inline(cell, `t${key}-${r}-${n}`)}</th> : <td key={n}>{inline(cell, `t${key}-${r}-${n}`)}</td>))}</tr>)}</tbody>
    </table></div>
  );
}

const CODE_SIGNS = /[;{}]|=>|==|:=|\(\)|^\s*(?:def|class|function|return|import|for|while|if|mov|push|pop|SELECT)\b/i;

/** A table written as columns lined up with spaces in a plain block (2026-12-08: a points table showed as a terminal):
 *  three or more columns, split by two or more spaces, the same number on (nearly) every row. Never code. */
export function alignedTable(body: string): { head: string[]; rows: string[][] } | null {
  const lines = body.split("\n").map((l) => l.replace(/\s+$/, "")).filter((l) => l.trim());
  if (lines.length < 3 || lines.some((l) => CODE_SIGNS.test(l))) return null;
  const split = lines.map((l) => l.trim().split(/\s{2,}|\t+/));
  const width = split[0]!.length;
  if (width < 3 || width > 12) return null;
  const word = (c: string) => /[a-z]{2,}/i.test(c) && !/^(?:0x)?[0-9a-f]{1,8}$/i.test(c);
  if (split[0]!.filter(word).length < Math.ceil(width / 2)) return null;  // a header of words, not a grid of numbers
  const fits = split.slice(1).filter((cells) => cells.length === width).length;
  if (fits < (lines.length - 1) * 0.8) return null;
  const rows = split.slice(1).map((cells) => (cells.length >= width ? [...cells.slice(0, width - 1), cells.slice(width - 1).join(" ")] : [...cells, ...Array(width - cells.length).fill("")]));
  return { head: split[0]!, rows };
}

function isTable(lines: string[], i: number): boolean {
  return lines[i]!.includes("|") && i + 1 < lines.length && lines[i + 1]!.includes("-") && TABLE_RULE.test(lines[i + 1]!);
}

/** Draw left-to-right flowcharts top-to-bottom instead: the phone version of a shared chat, where a wide flow would shrink to
 * an unreadable strip (components/Share.tsx). */
export const VerticalDiagrams = createContext(false);

export function verticalFlows(text: string): string {
  return text.replace(/(```mermaid[ \t]*\n(?:%%[^\n]*\n|\s*\n)*\s*(?:flowchart|graph))[ \t]+(?:LR|RL)\b/g, "$1 TB")
    .replace(/(\n[ \t]*direction[ \t]+)(?:LR|RL)\b/g, "$1TB");
}

export function RichText({ text, className }: { text: string; className?: string }) {
  const vertical = useContext(VerticalDiagrams);
  const blocks: ReactNode[] = [];
  const lines = (vertical ? verticalFlows(text ?? "") : text ?? "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i]!;
    if (line.startsWith("```")) {
      const language = line.slice(3).trim().toLowerCase();
      const code: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i]!.startsWith("```")) { code.push(lines[i]!); i += 1; }
      const closed = i < lines.length;
      i += 1;
      let body = code.join("\n");
      // a picture block wrapped in a plain fence, its label on the first line (seen 2026-12-07: ```text\nimages\nJensen_Huang.jpg | …)
      const first = code.findIndex((l) => l.trim());
      let pictures = language === "images" || language === "image" || language === "pictures";
      if (!pictures && PLAIN_FENCES.has(language) && first >= 0 && /^(?:images?|pictures?|photos?)\s*:?$/i.test(code[first]!.trim())) {
        pictures = true;
        body = code.slice(first + 1).join("\n");
      }
      if (pictures) {  // searches, never addresses: see WebImages
        if (closed) blocks.push(<WebImages key={`b${blocks.length}`} source={body} />);
        continue;
      }
      const aligned = closed && (PLAIN_FENCES.has(language) || language === "table") ? alignedTable(body) : null;
      if (aligned) { blocks.push(tableBlock(aligned.head, aligned.rows, blocks.length)); continue; }
      if (closed && (PLAIN_FENCES.has(language) || MATH_FENCES.has(language)) && isEquations(body)) { blocks.push(equationBlock(body, blocks.length)); continue; }
      const matrices = closed && MATRIX_LABELS.has(language) ? parseMatrices(body) : null;
      if (matrices) { blocks.push(<MatrixBlock key={`b${blocks.length}`} matrices={matrices} />); continue; }
      blocks.push(language === "mermaid"
        ? (closed ? <MermaidView key={`b${blocks.length}`} source={body} alt="A diagram from the answer" showSource /> : <p key={`b${blocks.length}`} className="meta">Drawing the diagram…</p>)
        : language === "quiz"
          ? <QuizBlock key={`b${blocks.length}`} source={body} finished={closed} />
          : <CodeBlock key={`b${blocks.length}`} code={body} language={language} />);
      continue;
    }
    // display maths on its own lines, the way many models write it: $$ ... $$ or \[ ... \] (2026-12-09: "every model has its own way")
    const display = line.trim().startsWith("$$") ? "$$" : line.trim().startsWith("\\[") ? "\\]" : "";
    if (display) {
      const math: string[] = [line.trim().slice(2)];
      let end = math[0]!.trimEnd().endsWith(display) && math[0]!.trim().length > display.length;
      while (!end && i + 1 < lines.length) {
        i += 1;
        math.push(lines[i]!);
        end = lines[i]!.trimEnd().endsWith(display);
      }
      i += 1;
      const inner = math.join("\n").trim().replace(display === "$$" ? /\$\$\s*$/ : /\\\]\s*$/, "").trim();
      if (inner) blocks.push(equationBlock(inner.replace(/\\\\\s*/g, "\n"), blocks.length));
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      const Tag = (["h2", "h3", "h4", "h5", "h5", "h5"] as const)[heading[1]!.length - 1]!;  // # main heading, ## section, ### sub-section
      blocks.push(<Tag key={`b${blocks.length}`} className="rich__heading">{inline(heading[2]!, `h${blocks.length}`)}</Tag>);
      i += 1;
      continue;
    }
    if (RULE.test(line)) { blocks.push(<hr key={`b${blocks.length}`} className="rich__rule" />); i += 1; continue; }
    if (isTable(lines, i)) {
      const head = cellsOf(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i]!.includes("|") && lines[i]!.trim()) { rows.push(cellsOf(lines[i]!)); i += 1; }
      blocks.push(tableBlock(head, rows, blocks.length));
      continue;
    }
    if (QUOTE.test(line)) {
      const said: string[] = [];
      while (i < lines.length && QUOTE.test(lines[i]!)) { said.push(lines[i]!.replace(QUOTE, "")); i += 1; }
      blocks.push(<blockquote key={`b${blocks.length}`} className="rich__quote">{inline(said.join(" "), `q${blocks.length}`)}</blockquote>);
      continue;
    }
    if (/^\s*[-*•]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items: string[] = [];
      while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/).test(lines[i]!)) {
        items.push(lines[i]!.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, ""));
        i += 1;
      }
      // numbered steps with a blank line between them are still steps 1, 2, 3
      const start = ordered ? Number(/\d+/.exec(line)?.[0] ?? 1) : undefined;
      blocks.push(ordered
        ? <ol key={`b${blocks.length}`} start={start}>{items.map((it, n) => <li key={n}>{inline(it, `l${n}`)}</li>)}</ol>
        : <ul key={`b${blocks.length}`}>{items.map((it, n) => <li key={n}>{inline(it, `l${n}`)}</li>)}</ul>);
      continue;
    }
    if (!line.trim()) { i += 1; continue; }
    const para: string[] = [];
    while (i < lines.length && lines[i]!.trim() && !lines[i]!.startsWith("```") && !LIST.test(lines[i]!) && !HEADING.test(lines[i]!) && !RULE.test(lines[i]!) && !QUOTE.test(lines[i]!) && !isTable(lines, i)) {
      para.push(lines[i]!);
      i += 1;
    }
    blocks.push(<p key={`b${blocks.length}`}>{inline(para.join(" "), `p${blocks.length}`)}</p>);
  }
  return <div className={`rich ${className ?? ""}`}>{blocks}</div>;
}

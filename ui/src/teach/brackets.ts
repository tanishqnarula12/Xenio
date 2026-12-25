// Which bracket belongs to which (2026-12-25, with a picture of GeeksforGeeks' editor: "how these are opening and closing, by which we
// can identify which is what, see the box"). Brackets inside strings and comments are text, not code: they pair with nothing.

const OPEN: Record<string, string> = { "(": ")", "[": "]", "{": "}" };
const CLOSE: Record<string, string> = { ")": "(", "]": "[", "}": "{" };

export interface Brackets { partner: Map<number, number>; alone: Set<number> }

export function brackets(code: string, language: string): Brackets {
  const partner = new Map<number, number>(), alone = new Set<number>();
  const open: number[] = [];
  const python = language === "python";
  for (let i = 0; i < code.length; i += 1) {
    const ch = code[i]!;
    if (python ? ch === "#" : ch === "/" && code[i + 1] === "/") { const end = code.indexOf("\n", i); if (end < 0) break; i = end; continue; }
    if (!python && ch === "/" && code[i + 1] === "*") { const end = code.indexOf("*/", i + 2); if (end < 0) break; i = end + 1; continue; }
    if (python && (code.startsWith('"""', i) || code.startsWith("'''", i))) { const end = code.indexOf(code.slice(i, i + 3), i + 3); if (end < 0) break; i = end + 2; continue; }
    if (ch === '"' || ch === "'" || (ch === "`" && language === "javascript")) {
      let end = i + 1;
      while (end < code.length && code[end] !== ch && (ch === "`" || code[end] !== "\n")) end += code[end] === "\\" ? 2 : 1;
      i = end;
      continue;
    }
    if (ch in OPEN) open.push(i);
    else if (ch in CLOSE) {
      // the nearest open one of its kind: what was opened after it and never closed stands alone
      let at = open.length - 1;
      while (at >= 0 && code[open[at]!] !== CLOSE[ch]) at -= 1;
      if (at < 0) { alone.add(i); continue; }
      for (const left of open.splice(at + 1)) alone.add(left);
      const from = open.pop()!;
      partner.set(from, i); partner.set(i, from);
    }
  }
  for (const left of open) alone.add(left);
  return { partner, alone };
}

export type Mark = "on" | "in" | "bad";
export interface Marked { marks: Map<number, Mark>; guide: { column: number; from: number; lines: number } | null }

/** What to box for a caret: the bracket it touches and its partner; else, softly, the pair it is inside. With the lines between them. */
export function marked(code: string, found: Brackets, caret: number): Marked {
  const marks = new Map<number, Mark>();
  if (caret < 0 || caret > code.length) return { marks, guide: null };
  let a = -1, b = -1, kind: Mark = "on";
  for (const at of [caret - 1, caret]) {
    const other = found.partner.get(at);
    if (other !== undefined) { a = Math.min(at, other); b = Math.max(at, other); break; }
    if (found.alone.has(at)) { marks.set(at, "bad"); return { marks, guide: null }; }
  }
  if (a < 0) {
    kind = "in";
    for (const [from, to] of found.partner) if (from < caret && to >= caret && from > a) { a = from; b = to; }
    if (a < 0) return { marks, guide: null };
  }
  marks.set(a, kind); marks.set(b, kind);
  const first = code.slice(0, a).split("\n").length - 1, last = first + code.slice(a, b).split("\n").length - 1;
  if (last - first < 2) return { marks, guide: null };
  const line = code.slice(code.lastIndexOf("\n", a - 1) + 1, a);
  let column = 0;
  for (const ch of /^[ \t]*/.exec(line)![0]) column += ch === "\t" ? 4 - (column % 4) : 1;
  return { marks, guide: { column, from: first + 1, lines: last - first - 1 } };
}

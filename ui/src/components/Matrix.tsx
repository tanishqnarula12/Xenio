/**
 * A matrix in an answer, drawn as one: an AES state, a key schedule, a 3x3 grid of numbers. Models write these as a plain
 * code block ("After ShiftRows:" then rows of bytes), which showed as a terminal window labelled "code" (2026-12-07:
 * "these graphs ain't correct"). A block whose lines are rows of short values of one width is a matrix: a line ending in ":"
 * names the one under it, and words after a row ("(row 1: shifted left 1)") stay beside that row.
 */

export interface Matrix {
  caption: string;
  rows: { cells: string[]; note: string }[];
}

const CELL = /^[-+]?[\w.'/%°]{1,7}$/;

function row(line: string): { cells: string[]; note: string } | null {
  let text = line.trim();
  if (/^[[|]/.test(text)) text = text.replace(/^[[|]\s*/, "").replace(/\s*[\]|]$/, "");  // [ a b c ] and | a b c | as well
  let note = "";
  const split = /\s{3,}|\t+|\s+(?=\()/.exec(text);  // the note: after a wide gap, or in brackets
  if (split && split.index > 0) {
    const rest = text.slice(split.index).trim();
    if (!CELL.test(rest.split(/\s+/)[0]!) || rest.startsWith("(") || /[a-z]{4,}/i.test(rest)) {
      note = rest.replace(/^\((.*)\)$/, "$1");
      text = text.slice(0, split.index);
    }
  }
  const cells = text.split(/[\s,]+/).filter(Boolean);
  if (cells.length < 2 || cells.length > 10 || !cells.every((c) => CELL.test(c))) return null;
  if (cells.filter((c) => /^[a-z]{4,}$/i.test(c) && !/^[0-9a-f]+$/i.test(c)).length > cells.length / 2) return null;  // words, not values
  return { cells, note };
}

/** The matrices in a block, or null when it is not only matrices (then it stays a code block). */
export function parseMatrices(source: string): Matrix[] | null {
  const out: Matrix[] = [];
  let current: Matrix | null = null;
  for (const raw of source.split("\n")) {
    const line = raw.trim();
    if (!line) { current = null; continue; }
    if (/:\s*$/.test(line) && line.length <= 80 && !row(line.replace(/:\s*$/, ""))) {
      current = { caption: line.replace(/:\s*$/, ""), rows: [] };
      out.push(current);
      continue;
    }
    const r = row(line);
    if (!r) return null;
    if (!current) { current = { caption: "", rows: [] }; out.push(current); }
    current.rows.push(r);
  }
  const kept = out.filter((m) => m.rows.length);
  if (!kept.length || kept.some((m) => m.rows.length < 2 || new Set(m.rows.map((r) => r.cells.length)).size !== 1)) return null;
  return kept;
}

export function MatrixBlock({ matrices }: { matrices: Matrix[] }) {
  return (
    <div className="matrices">
      {matrices.map((m, k) => (
        <figure key={k} className="matrix">
          {m.caption && <figcaption className="matrix__caption">{m.caption}</figcaption>}
          <table className="matrix__grid" aria-label={m.caption || "A matrix"}>
            <tbody>
              {m.rows.map((r, i) => (
                <tr key={i}>
                  {r.cells.map((c, j) => <td key={j} className="matrix__cell">{c}</td>)}
                  {m.rows.some((x) => x.note) && <td className="matrix__note">{r.note}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </figure>
      ))}
    </div>
  );
}

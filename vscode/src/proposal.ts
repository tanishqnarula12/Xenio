/**
 * What an Edit, MultiEdit or Write would turn a file into: the same rules as the engine's tools (app/code/tools.py),
 * so the diff you approve is exactly the change that will be made. Pure, so it is tested without VS Code.
 */

export interface EditArgs {
  path?: string;
  old_string?: string;
  new_string?: string;
  replace_all?: boolean;
  edits?: { old_string?: string; new_string?: string; replace_all?: boolean }[];
  content?: string;
}

function replace(text: string, oldS: string, newS: string, all: boolean): string {
  if (!oldS) throw new Error("old_string is empty");
  const count = text.split(oldS).length - 1;
  if (count === 0) throw new Error("old_string is not in the file");
  if (count > 1 && !all) throw new Error(`old_string appears ${count} times`);
  return all ? text.split(oldS).join(newS) : text.replace(oldS, () => newS);
}

/** The file's text after the change, or an Error saying why the change cannot apply (shown, never guessed). */
export function proposed(tool: string, args: EditArgs, current: string | null): string | Error {
  try {
    if (tool === "Write") return String(args.content ?? "");
    if (current === null) return new Error("the file does not exist");
    if (tool === "Edit") return replace(current, String(args.old_string ?? ""), String(args.new_string ?? ""), !!args.replace_all);
    if (tool === "MultiEdit") {
      let text = current;
      for (const e of args.edits ?? []) text = replace(text, String(e.old_string ?? ""), String(e.new_string ?? ""), !!e.replace_all);
      return text;
    }
    return new Error(`${tool} is not a change to a file`);
  } catch (err) {
    return err instanceof Error ? err : new Error(String(err));
  }
}

/** "+3 −1": how many lines a change adds and removes (a line-level count, for the card). */
export function lineCounts(before: string, after: string): { added: number; removed: number } {
  const a = before.split("\n"), b = after.split("\n");
  const seen = new Map<string, number>();
  for (const line of a) seen.set(line, (seen.get(line) ?? 0) + 1);
  let kept = 0;
  for (const line of b) {
    const n = seen.get(line) ?? 0;
    if (n > 0) { kept++; seen.set(line, n - 1); }
  }
  return { added: b.length - kept, removed: a.length - kept };
}

/** The position of `symbol` on a 1-based line, for the language server (its middle, so a partial match still lands). */
export function symbolColumn(lineText: string, symbol: string): number {
  if (!symbol) return 0;
  const re = new RegExp(`\\b${symbol.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`);
  const m = re.exec(lineText);
  const at = m ? m.index : lineText.indexOf(symbol);
  return at < 0 ? -1 : at + Math.floor(symbol.length / 2);
}

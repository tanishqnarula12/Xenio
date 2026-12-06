/**
 * What only the editor can do for XENIO Code: apply a change as a real, undoable edit; show the diff before you
 * accept it; and answer from the language servers (Problems, definitions, references).
 */
import * as path from "path";
import * as vscode from "vscode";
import { EditArgs, proposed, symbolColumn } from "./proposal";

export const PROPOSED_SCHEME = "xenio-proposed";

/** Holds the proposed text of a change so VS Code's diff editor can show it next to the file. */
export class ProposedContent implements vscode.TextDocumentContentProvider {
  private texts = new Map<string, string>();
  private changed = new vscode.EventEmitter<vscode.Uri>();
  readonly onDidChange = this.changed.event;

  set(uri: vscode.Uri, text: string): void {
    this.texts.set(uri.toString(), text);
    this.changed.fire(uri);
  }

  drop(uri: vscode.Uri): void {
    this.texts.delete(uri.toString());
  }

  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.texts.get(uri.toString()) ?? "";
  }
}

async function currentText(file: vscode.Uri): Promise<string | null> {
  const open = vscode.workspace.textDocuments.find((d) => d.uri.fsPath === file.fsPath);
  if (open) return open.getText();
  try {
    return Buffer.from(await vscode.workspace.fs.readFile(file)).toString("utf8");
  } catch {
    return null;
  }
}

/** Opens the diff of a change XENIO asks to make: the file on the left, what it would become on the right. */
export async function showProposal(provider: ProposedContent, tool: string, args: EditArgs, root: string, id: string): Promise<{ uri: vscode.Uri; error?: string } | null> {
  if (!args.path) return null;
  const file = vscode.Uri.file(path.isAbsolute(args.path) ? args.path : path.join(root, args.path));
  const before = await currentText(file);
  const after = proposed(tool, args, before);
  if (after instanceof Error) return { uri: file, error: after.message };
  const right = vscode.Uri.from({ scheme: PROPOSED_SCHEME, path: file.path, query: id });
  provider.set(right, after);
  const left = before === null ? vscode.Uri.from({ scheme: PROPOSED_SCHEME, path: file.path, query: `${id}-empty` }) : file;
  if (before === null) provider.set(left, "");
  await vscode.commands.executeCommand("vscode.diff", left, right, `XENIO: ${path.basename(file.fsPath)} ${before === null ? "(new file)" : "↔ proposed"}`,
                                       { preview: true, preserveFocus: true });
  return { uri: right };
}

/** workspace/applyEdit: the whole new text, applied as one edit (Cmd+Z undoes it) and saved. */
export async function applyEdit(params: { path: string; text: string }): Promise<{ applied: boolean; reason?: string }> {
  const file = vscode.Uri.file(params.path);
  const edit = new vscode.WorkspaceEdit();
  let exists = true;
  try {
    await vscode.workspace.fs.stat(file);
  } catch {
    exists = false;
  }
  if (!exists) {
    edit.createFile(file, { ignoreIfExists: true });
    edit.insert(file, new vscode.Position(0, 0), params.text);
  } else {
    const doc = await vscode.workspace.openTextDocument(file);
    edit.replace(file, new vscode.Range(doc.positionAt(0), doc.positionAt(doc.getText().length)), params.text);
  }
  const ok = await vscode.workspace.applyEdit(edit);
  if (!ok) return { applied: false, reason: "VS Code refused the edit" };
  const doc = await vscode.workspace.openTextDocument(file);
  await doc.save();
  return { applied: true };
}

const SEVERITY = ["error", "warning", "info", "hint"];

/** editor/diagnostics: the Problems panel, for one file or all. */
export function diagnostics(params: { path?: string }) {
  const pairs: [vscode.Uri, readonly vscode.Diagnostic[]][] = params.path
    ? [[vscode.Uri.file(params.path), vscode.languages.getDiagnostics(vscode.Uri.file(params.path))]]
    : vscode.languages.getDiagnostics();
  const out = [];
  for (const [uri, list] of pairs) {
    for (const d of list) {
      out.push({ path: uri.fsPath, line: d.range.start.line + 1, character: d.range.start.character + 1,
                 severity: SEVERITY[d.severity] ?? "info", message: d.message, source: d.source ?? "" });
    }
  }
  out.sort((a, b) => SEVERITY.indexOf(a.severity) - SEVERITY.indexOf(b.severity));
  return { diagnostics: out };
}

/** editor/definition and editor/references: from the language server, at the symbol on the given line. */
export async function locate(kind: "definition" | "references", params: { path: string; line: number; symbol: string }) {
  const file = vscode.Uri.file(params.path);
  const doc = await vscode.workspace.openTextDocument(file);
  const lineNo = Math.max(0, Math.min(doc.lineCount - 1, (params.line || 1) - 1));
  let col = symbolColumn(doc.lineAt(lineNo).text, params.symbol);
  let line = lineNo;
  if (col < 0) {  // not on that line: its first use in the file
    const at = doc.getText().search(new RegExp(`\\b${params.symbol.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`));
    if (at < 0) return { locations: [] };
    const pos = doc.positionAt(at + Math.floor(params.symbol.length / 2));
    line = pos.line;
    col = pos.character;
  }
  const position = new vscode.Position(line, col);
  const command = kind === "definition" ? "vscode.executeDefinitionProvider" : "vscode.executeReferenceProvider";
  const found = (await vscode.commands.executeCommand<(vscode.Location | vscode.LocationLink)[]>(command, file, position)) ?? [];
  const locations = [];
  for (const loc of found.slice(0, 100)) {
    const uri = "targetUri" in loc ? loc.targetUri : loc.uri;
    const range = "targetRange" in loc ? loc.targetRange : loc.range;
    let text = "";
    try {
      text = (await vscode.workspace.openTextDocument(uri)).lineAt(range.start.line).text;
    } catch {
      text = "";
    }
    locations.push({ path: uri.fsPath, line: range.start.line + 1, text });
  }
  return { locations };
}

/** What you are looking at, sent with your message: the open file and what you selected in it. */
export function editorContext(root: string): { text: string; label: string } | null {
  const ed = vscode.window.activeTextEditor;
  if (!ed || ed.document.uri.scheme !== "file") return null;
  const rel = path.relative(root, ed.document.uri.fsPath);
  if (rel.startsWith("..")) return null;
  const sel = ed.selection;
  if (sel && !sel.isEmpty) {
    const text = ed.document.getText(sel).slice(0, 20000);
    const lines = sel.end.line - sel.start.line + 1;
    return { label: `⧉ ${lines} line${lines === 1 ? "" : "s"} selected in ${rel}`,
             text: `\n\n<editor_context>\nThe user selected lines ${sel.start.line + 1}-${sel.end.line + 1} of ${rel}:\n\`\`\`\n${text}\n\`\`\`\n</editor_context>` };
  }
  return { label: `⧉ ${rel}`, text: `\n\n<editor_context>\nThe user has ${rel} open (cursor on line ${sel.active.line + 1}).\n</editor_context>` };
}

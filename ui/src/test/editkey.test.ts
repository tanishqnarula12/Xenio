import { describe, expect, it } from "vitest";
import { editKey } from "../teach/code";

/** `|` marks the caret: runs one key and returns the code with the caret marked again. */
const press = (text: string, key: string, language = "cpp") => {
  const at = text.indexOf("|");
  const out = editKey(text.replace("|", ""), at, at, key, language);
  return out ? out.code.slice(0, out.caret) + "|" + out.code.slice(out.caret) : null;
};

describe("the code editor types like other editors", () => {
  it("closes brackets and quotes, and types over a closer that is already there", () => {
    expect(press("if (x) |", "{")).toBe("if (x) {|}");
    expect(press("f|", "(")).toBe("f(|)");
    expect(press("s = |", '"')).toBe('s = "|"');
    expect(press("f(a|)", ")")).toBe("f(a)|");
    expect(press('s = "ab|"', '"')).toBe('s = "ab"|');
    expect(press("don|", "'")).toBeNull();  // an apostrophe in a word is not a pair
    expect(press("|word", "(")).toBeNull();
  });

  it("Enter keeps the indent, goes one level deeper after { or Python's :, and opens {} onto its own lines", () => {
    expect(press("    int x = 1;|", "Enter")).toBe("    int x = 1;\n    |");
    expect(press("    for (int i = 0; i < n; i++) {|}", "Enter")).toBe("    for (int i = 0; i < n; i++) {\n        |\n    }");
    expect(press("    for i in range(n):|", "Enter", "python")).toBe("    for i in range(n):\n        |");
    expect(press("x = 1|", "Enter", "python")).toBe("x = 1\n|");
  });

  it("Backspace removes an empty pair or one indent level, and } on its own line goes back a level", () => {
    expect(press("f(|)", "Backspace")).toBe("f|");
    expect(press("    if (x) {\n        |", "Backspace")).toBe("    if (x) {\n    |");
    expect(press("    if (x) {\n        x++;\n        |", "}")).toBe("    if (x) {\n        x++;\n    }|");
    expect(press("ab|", "Backspace")).toBeNull();
  });
});

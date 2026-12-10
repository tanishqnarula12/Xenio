import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RichText } from "../components/RichText";

// 2026-12-09: chemical equations came back in a "text" fence and showed as a code terminal with a Copy button. Every model writes
// formulas its own way; each way here shows as a formula card, and real code stays code.
const card = () => screen.queryAllByRole("math");

describe("formulas in answers, however the model wrote them", () => {
  it.each([
    ["a text fence (as in the screenshot)", "```text\nCFCl₃ + UV → CFCl₂ + Cl\n```"],
    ["a fence with no label", "```\nCl + O₃ → ClO + O₂\nClO + O → Cl + O₂\n```"],
    ["a math fence", "```math\na^2 + b^2 = c^2\n```"],
    ["a chem fence with ASCII arrows", "```chem\nCFCl3 + UV -> CFCl2 + Cl\n```"],
    ["display maths with $$", "$$\\ce{2H2 + O2 -> 2H2O}$$"],
    ["display maths with \\[ \\] over lines", "\\[\nE = mc^2\n\\]"],
  ])("%s shows as a formula, not a terminal", (_name, text) => {
    render(<RichText text={text} />);
    expect(card()).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /copy/i })).not.toBeInTheDocument();
  });

  it("chemical digits become subscripts and a coefficient stays", () => {
    const { container } = render(<RichText text={"```\nCFCl3 + UV -> CFCl2 + Cl\n2H2 + O2 -> 2H2O\n```"} />);
    const subs = [...container.querySelectorAll(".rich__equations sub")].map((s) => s.textContent);
    expect(subs).toEqual(["3", "2", "2", "2", "2"]);
    expect(container.querySelector(".rich__equations")!.textContent).toContain("→");
    expect(container.querySelector(".rich__equations")!.textContent).toMatch(/^CFCl3/);  // shown as CFCl, then a subscript 3
  });

  it.each([
    ["python", "```python\nx = 5\nprint(x)\n```"],
    ["C++ in a text fence", "```text\nint x = 5;\nfor (int i = 0; i < n; ++i) {\n```"],
    ["a comparison", "```\nif a == b:\n```"],
  ])("real code stays code: %s", (_name, text) => {
    render(<RichText text={text} />);
    expect(card()).toHaveLength(0);
  });
});

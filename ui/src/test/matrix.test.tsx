import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RichText } from "../components/RichText";
import { parseMatrices } from "../components/Matrix";

// 2026-12-07: an AES lesson's state matrices were shown as terminal windows labelled "code"
describe("matrices in an answer", () => {
  it("reads a captioned state, and notes beside rows", () => {
    const m = parseMatrices("After ShiftRows:\nb9 7d ed 6e      (row 0: unchanged)\n67 93 4a 89      (row 1: shifted left 1)\n7c 7c 7c 7c\nb4 b4 b4 b4");
    expect(m).toHaveLength(1);
    expect(m![0]!.caption).toBe("After ShiftRows");
    expect(m![0]!.rows[1]).toEqual({ cells: ["67", "93", "4a", "89"], note: "row 1: shifted left 1" });
  });

  it("reads several in one block, and other subjects' grids", () => {
    expect(parseMatrices("State before round:\ndb 13 53 45\nf2 0a 22 5c\n\nKey:\n2b 7e\n15 16")!.map((x) => x.caption)).toEqual(["State before round", "Key"]);
    expect(parseMatrices("[ 1  2  3 ]\n[ 4  5  6 ]\n[ 7  8  9 ]")![0]!.rows.map((r) => r.cells.join(""))).toEqual(["123", "456", "789"]);
    expect(parseMatrices("1 0 1\n0 1 0")).not.toBeNull();
  });

  it("leaves code, prose and ragged rows as they are", () => {
    for (const notMatrix of ["def add(a, b):\n    return a + b", "npm install\nnpm run build", "this is a sentence\nand another one here", "1 2 3\n4 5", "ab"]) {
      expect(parseMatrices(notMatrix), notMatrix).toBeNull();
    }
  });

  it("is drawn as a grid in an answer, and a code block with a language stays code", () => {
    const { container } = render(<RichText text={"Before:\n\n```\nState:\ndb 13 53 45\nf2 0a 22 5c\n01 01 01 01\nc6 c6 c6 c6\n```\n\n```python\nprint(1)\n```"} />);
    expect(screen.getByRole("table", { name: "State" })).toBeInTheDocument();
    expect(screen.getAllByRole("cell").filter((c) => c.className === "matrix__cell")).toHaveLength(16);
    expect(container.querySelector(".term__code")?.textContent).toBe("print(1)");
  });

  it("draws a block labelled grid (or table, state, hex) as a grid, but never a programming language", () => {
    const grid = "State matrix (bytes):\ns0  s4  s8   s12\ns1  s5  s9   s13\ns2  s6  s10  s14\ns3  s7  s11  s15";
    for (const label of ["grid", "state", "hex", "table"]) {
      const { container, unmount } = render(<RichText text={"```" + label + "\n" + grid + "\n```"} />);
      expect(container.querySelectorAll(".matrix__cell")).toHaveLength(16);
      expect(container.querySelector(".matrix__caption")?.textContent).toBe("State matrix (bytes)");
      expect(container.querySelector(".term")).toBeNull();
      unmount();
    }
    const { container } = render(<RichText text={"```asm\nmov eax, 1\nmov ebx, 2\n```"} />);
    expect(container.querySelector(".term")).not.toBeNull();
  });
});

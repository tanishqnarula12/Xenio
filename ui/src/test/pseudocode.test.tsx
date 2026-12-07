import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RichText } from "../components/RichText";
import { looksLikeCode } from "../teach/code";

const AES = `AES-128-Encrypt(plaintext, key):
    roundKeys = KeyExpansion(key)       // 11 round keys
    state = plaintext                   // load into 4x4 state

    AddRoundKey(state, roundKeys[0])

    for round = 1 to 9:
        SubBytes(state)
        ShiftRows(state)
        MixColumns(state)
        AddRoundKey(state, roundKeys[round])

    // final round (no MixColumns)
    SubBytes(state)
    ShiftRows(state)
    AddRoundKey(state, roundKeys[10])

    return state as ciphertext`;

describe("pseudocode and other languages get colours", () => {
  it("an algorithm in a text block is shown as pseudocode, coloured, with the text unchanged", () => {
    const { container } = render(<RichText text={"```text\n" + AES + "\n```"} />);
    expect(container.querySelector(".term__label")?.textContent).toBe("Pseudocode");
    const code = container.querySelector(".term__code")!;
    expect(code.textContent).toBe(AES);  // copy gives exactly what was written
    const kinds = (cls: string) => [...code.querySelectorAll(cls)].map((e) => e.textContent);
    expect(kinds(".tok-keyword")).toEqual(expect.arrayContaining(["for", "to", "return", "as"]));
    expect(kinds(".tok-fn")).toEqual(expect.arrayContaining(["KeyExpansion", "SubBytes", "MixColumns", "AddRoundKey"]));
    expect(kinds(".tok-comment")).toEqual(expect.arrayContaining(["// 11 round keys", "// final round (no MixColumns)"]));
    expect(kinds(".tok-number")).toEqual(expect.arrayContaining(["1", "9", "10"]));
  });

  it("prose and pictures in a text block stay plain", () => {
    expect(looksLikeCode("The quick brown fox\njumps over the lazy dog.\nAnd then it ran for home.")).toBe(false);
    const { container } = render(<RichText text={"```\n+---+    +---+\n| A | -> | B |\n+---+    +---+\n```"} />);
    expect(container.querySelector(".tok-keyword, .tok-fn")).toBeNull();
    expect(container.querySelector(".term__label")?.textContent).toBe("text");
  });

  it("a language XENIO cannot run still gets colours", () => {
    const { container } = render(<RichText text={"```go\nfunc main() {\n  // hi\n  fmt.Println(\"x\", 2)\n}\n```"} />);
    expect(container.querySelector(".term__label")?.textContent).toBe("go");
    expect([...container.querySelectorAll(".tok-keyword")].map((e) => e.textContent)).toContain("func");
    expect(container.querySelector(".tok-fn")?.textContent).toBe("main");
    expect(container.querySelector(".tok-comment")?.textContent).toBe("// hi");
    expect(container.querySelector(".tok-string")?.textContent).toBe("\"x\"");
  });
});

import { afterEach, describe, expect, it } from "vitest";
import { computerOf, inWords, sayComputer } from "../state/words";

let stop = (): void => undefined;
afterEach(() => { stop(); document.body.innerHTML = ""; delete document.documentElement.dataset.platform; });
const settled = () => new Promise((r) => setTimeout(r, 0));

describe("XENIO's words for the computer it is on", () => {
  it("says PC on Windows and computer on Linux", () => {
    expect(computerOf("darwin")).toBe("");
    expect(inWords("Runs on your Mac. This Mac is on; the Mac sleeps.", computerOf("win32"))).toBe("Runs on your PC. This PC is on; the PC sleeps.");
    expect(inWords("a token goes to your Mac's Keychain", computerOf("win32"))).toBe("a token goes to Windows' Credential Manager");
    expect(inWords("kept in your Keychain", computerOf("linux"))).toBe("kept in your keyring");
    expect(inWords("Run (⌘↵), submit (⌘⇧↵)", "computer")).toBe("Run (Ctrl+Enter), submit (Ctrl+Shift+Enter)");
  });

  it("changes what is there and what comes later, but never what people wrote", async () => {
    document.body.innerHTML = `<p id="a" title="On your Mac">On your Mac</p><div class="msg"><p id="b">I love my Mac, this Mac</p></div><textarea id="c">this Mac</textarea>`;
    stop = sayComputer("win32");
    const say = (id: string) => document.getElementById(id)!.textContent;
    expect(say("a")).toBe("On your PC");
    expect(document.getElementById("a")!.title).toBe("On your PC");
    expect(say("b")).toBe("I love my Mac, this Mac");
    expect(say("c")).toBe("this Mac");
    const late = document.createElement("p");
    late.id = "d";
    late.textContent = "Open it on this Mac";
    document.body.append(late);
    await settled();
    expect(say("d")).toBe("Open it on this PC");
    late.firstChild!.nodeValue = "The Mac is asleep";
    await settled();
    expect(say("d")).toBe("The PC is asleep");
  });

  it("does nothing at all on a Mac", async () => {
    document.body.innerHTML = `<p id="a">On your Mac (⌘↵)</p>`;
    stop = sayComputer("darwin");
    await settled();
    expect(document.getElementById("a")!.textContent).toBe("On your Mac (⌘↵)");
    expect(document.documentElement.dataset.platform).toBeUndefined();
  });
});

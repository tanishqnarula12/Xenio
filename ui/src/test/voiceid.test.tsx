import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { VoiceIdStatus } from "../api/types";
import { VoiceIdSection } from "../pages/VoiceId";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { FakeApi } from "./fakes";

/** Voice ID in Settings: three phrases read once, then XENIO acts only on the owner's voice */

const base: VoiceIdStatus = { enrolled: false, enabled: false, threshold: 0.6, enrolled_at: "", configured: true, samples: 0, needed: 3,
  phrases: ["Phrase one is here.", "Phrase two is here.", "Phrase three is here."], min_seconds: 1 };

function mount(api: FakeApi, engine = true) {
  const store = new Store();
  const app = new AppController(api, store);
  return render(<AppProvider store={store} app={app}><VoiceIdSection engine={engine} /></AppProvider>);
}

describe("Voice ID", () => {
  it("is set up by reading three phrases on XENIO's microphone, then it is on", async () => {
    const api = new FakeApi();
    let st = { ...base };
    api.voiceId.mockImplementation(async (op: string) => {
      if (op === "sample") st = { ...st, samples: st.samples + 1, agree: st.samples ? [0.88] : [] };
      if (op === "restart") st = { ...st, samples: 0 };
      if (op === "finish") st = { ...st, samples: 0, enrolled: true, enabled: true, enrolled_at: "2026-12-11T07:00:00" };
      return st;
    });
    mount(api);
    expect(await screen.findByText("Not set up")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Set up Voice ID/ }));
    const setup = await screen.findByLabelText("Set up Voice ID");
    expect(within(setup).getByText("Phrase one is here.", { selector: "blockquote" })).toBeInTheDocument();
    for (const n of [1, 2, 3]) await userEvent.click(within(setup).getByRole("button", { name: `Record phrase ${n} of 3` }));
    expect(within(setup).getAllByLabelText("recorded")).toHaveLength(3);
    expect(within(setup).getAllByText(/agrees 0.88/)).toHaveLength(2);  // phrases 2 and 3 against the ones before
    await userEvent.click(within(setup).getByRole("button", { name: /Save my voiceprint/ }));
    expect(await screen.findByText("On")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Act only on my voice" })).toBeChecked();
    expect(api.voiceId.mock.calls.map(([op]) => op)).toEqual(["status", "restart", "sample", "sample", "sample", "finish"]);
  });

  it("Test says whether it was you, with the score; Forget asks first", async () => {
    const api = new FakeApi();
    const on = { ...base, enrolled: true, enabled: true };
    api.voiceId.mockImplementation(async (op: string) => (op === "test" ? { ...on, test: { kind: "not_you", score: 0.21, why: "" } }
      : op === "forget" ? base : on) as VoiceIdStatus);
    mount(api);
    await userEvent.click(await screen.findByRole("button", { name: /Test my voice/ }));
    expect(await screen.findByRole("status")).toHaveTextContent("Not a match: 0.21 (needs 0.60)");
    await userEvent.click(screen.getByRole("button", { name: "Forget my voiceprint" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Forget it" }));
    expect(await screen.findByText("Not set up")).toBeInTheDocument();
  });

  it("without XENIO's microphone it cannot record, and says why", async () => {
    const api = new FakeApi();
    mount(api, false);
    expect(await screen.findByText(/needs XENIO's own microphone/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Set up Voice ID/ })).toBeDisabled();
  });
});

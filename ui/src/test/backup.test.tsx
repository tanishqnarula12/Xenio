import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { BackupStatus } from "../api/types";
import { BackupSection } from "../pages/Backup";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { FakeApi } from "./fakes";

/** Backup to Google Drive in Settings: connect, a passphrase (sent once, never shown back), back up now, daily */

function mount(api: FakeApi) {
  const store = new Store();
  return render(<AppProvider store={store} app={new AppController(api, store)}><BackupSection /></AppProvider>);
}
const base: BackupStatus = { drive: false, account: "", drive_problem: "Google is connected without Drive permission", passphrase: false, daily: true,
  running: false, connecting: false, last_ok: "", last_name: "", last_size: 0, last_error: "", last_try: "", keep: 14, backups: [] };

describe("Backup to Google Drive", () => {
  it("connects Drive, saves the passphrase, and backs up", async () => {
    const api = new FakeApi();
    let st = { ...base };
    api.backup.mockImplementation(async (op: string, extra?: { passphrase?: string }) => {
      if (op === "connect") st = { ...st, drive: true, account: "owner@example.com", drive_problem: "" };
      if (op === "passphrase") { expect(extra?.passphrase).toBe("a long passphrase"); st = { ...st, passphrase: true }; }
      if (op === "now") st = { ...st, last_ok: "2026-12-11T09:00:00", last_try: "2026-12-11T09:00:00", last_size: 31_400_000,
        backups: [{ name: "xenio-backup-20261211-090000.xenio", size: 31_400_000, created: "2026-12-11T09:00:00Z" }] };
      return st;
    });
    mount(api);
    expect(await screen.findByText("Drive not connected")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Back up now/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /Connect Google Drive/ }));
    expect(await screen.findByText("Drive connected")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Backup passphrase"), "a long passphrase");
    await userEvent.type(screen.getByLabelText("Again"), "a long passphrase");
    await userEvent.click(screen.getByRole("button", { name: "Save passphrase" }));
    expect(await screen.findByText("Passphrase set")).toBeInTheDocument();
    expect(screen.queryByDisplayValue("a long passphrase")).toBeNull();  // gone from the page once saved
    await userEvent.click(screen.getByRole("button", { name: /Back up now/ }));
    expect(await screen.findByText(/Last backup .* 31.4 MB/)).toBeInTheDocument();
    expect(screen.getByText("1 in Drive")).toBeInTheDocument();
  });

  it("two different passphrases are not saved", async () => {
    const api = new FakeApi();
    api.backup.mockResolvedValue({ ...base, drive: true });
    mount(api);
    await userEvent.type(await screen.findByLabelText("Backup passphrase"), "a long passphrase");
    await userEvent.type(screen.getByLabelText("Again"), "another passphrase");
    await userEvent.click(screen.getByRole("button", { name: "Save passphrase" }));
    expect(await screen.findByText(/not the same/)).toBeInTheDocument();
    expect(api.backup).not.toHaveBeenCalledWith("passphrase", expect.anything());
  });
});

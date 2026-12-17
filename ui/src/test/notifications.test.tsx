import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { NotificationItem } from "../api/types";
import { AppController } from "../state/controller";
import { Store } from "../state/store";
import { FakeApi, renderApp } from "./fakes";

/** The notification centre on Home, and the brief XENIO reads when it is first opened in the day. */

const note = (id: number, over: Partial<NotificationItem> = {}): NotificationItem => ({
  id, title: "Reminder", message: `Note ${id}`, priority: "normal", source: "reminder", created: "2026-12-16T09:00:00",
  action_required: false, read: false, ...over,
});

describe("Notification centre", () => {
  it("shows the unread count on Home, lists what XENIO told you, and marks it read", async () => {
    const api = new FakeApi();
    api.notes = [note(3, { title: "Engineering", message: "The login fix is done", source: "engineering", priority: "high" }),
      note(2, { message: "Stand-up in 10 minutes" }), note(1, { read: true, message: "Old one" })];
    await renderApp(api);
    const bell = await screen.findByRole("button", { name: "Notifications, 2 unread" });
    await userEvent.click(bell);
    const panel = screen.getByRole("dialog", { name: "Notifications" });
    expect(bell).toHaveAttribute("aria-expanded", "true");
    expect(within(panel).getByText("The login fix is done")).toBeInTheDocument();
    expect(within(panel).getByText("Stand-up in 10 minutes")).toBeInTheDocument();
    expect(within(panel).getByText("Old one")).toBeInTheDocument();
    expect(within(panel).getAllByText("(unread)")).toHaveLength(2);
    await userEvent.click(within(panel).getByRole("button", { name: "Mark all read" }));
    expect(api.notificationsOp).toHaveBeenCalledWith("read");
    expect(await screen.findByRole("button", { name: "Notifications" })).toBeInTheDocument();
    expect(within(panel).queryByText("(unread)")).not.toBeInTheDocument();
  });

  it("closes on Escape (focus back on the bell, the rest marked read) and Clear empties it", async () => {
    const api = new FakeApi();
    api.notes = [note(1)];
    await renderApp(api);
    const bell = await screen.findByRole("button", { name: "Notifications, 1 unread" });
    await userEvent.click(bell);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Notifications" })).not.toBeInTheDocument();
    expect(bell).toHaveFocus();
    await waitFor(() => expect(api.notificationsOp).toHaveBeenCalledWith("read"));
    await userEvent.click(bell);
    await userEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(api.notificationsOp).toHaveBeenCalledWith("clear");
    expect(await screen.findByText(/Nothing new/)).toBeInTheDocument();
  });

  it("re-reads when XENIO says a new one arrived", async () => {
    const api = new FakeApi();
    const { store } = await renderApp(api);
    await screen.findByRole("button", { name: "Notifications" });
    api.notes = [note(5, { message: "Your 9 AM check ran" })];
    act(() => store.apply({ v: 1, seq: 99, id: "e99", type: "notification", at: "2026-12-16T09:00:00", data: { title: "Schedule", message: "Your 9 AM check ran" } }));
    expect(await screen.findByRole("button", { name: "Notifications, 1 unread" })).toBeInTheDocument();
  });
});

describe("Brief on the first open of the day", () => {
  it("the main page tells XENIO it was opened; the floating orb's page never does", async () => {
    const api = new FakeApi();
    await new AppController(api, new Store()).init();
    expect(api.briefOp).toHaveBeenCalledWith("opened");
    const quiet = new FakeApi();
    const orb = new AppController(quiet, new Store());
    orb.silent = true;
    await orb.init();
    expect(quiet.briefOp).not.toHaveBeenCalledWith("opened");
  });
});

import { act as settle, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MailDesk } from "../mail/MailDesk";
import { promise } from "../mail/Outreach";
import type { Campaign, MailAct, MailState, Me, Prospect, Sheet } from "../mail/types";
import { agreed, digest, letter, mailState, need } from "./fakes";

const numbers = { all: 4, written: 0, answered: 0, interested: 0, quiet: 0, bounced: 0, needs: 1, ready: 3, asked: 0, looking: 0, to_go: 3, skipped: 0, reach: "3 companies", wait: 0, talks: 0 };
const campaign = (patch: Partial<Campaign> = {}): Campaign => ({
  id: "K1", name: "Internships", state: "draft", goal: "An internship", about: "", how: "", per_day: 15, follow: 2, weekdays: true, from_time: "09:30", to_time: "17:30", each_first: false, attach: "", attach_is: "", alone: true,
  why: "", made: 900, started: null, numbers, outlook: "Ready to write to 3 companies. 1 needs something from you.", today: "", spent: 0, estimate: 0, ...patch,
});
const one = (patch: Partial<Prospect> = {}): Prospect => ({
  id: "P1", company: "Acme", person: "", title: "", role: "", address: "careers@acme.example", site: "acme.example", note: "", state: "ready", step: 0, next_at: null, subject: "Internship at Acme", body: "Hello Acme team",
  why: "", stance: "", answer: "", sent: null, answered: null, thread: "", waits_for: "", date: null, ...patch,
});
const me: Me = { about: "Studies computer science\nBuilt a voice assistant", links: { site: "https://sam.example", github: "https://github.com/sam", linkedin: "" }, resume: "cv.pdf", read: 900, reads_pdf: true };
const sheet = (patch: Partial<Sheet> = {}): Sheet => ({
  name: "hr.xlsx", tab: "", left_out: 0, examples: 0, rows: [["1", "Acme", "Priya", "hr@acme.example", "Pune"], ["2", "Bolt", "", "", "Delhi"]],
  columns: [{ title: "S.No", kind: "" }, { title: "Company Name", kind: "company" }, { title: "HR", kind: "person" }, { title: "Mail ID", kind: "address" }, { title: "City", kind: "" }], ...patch,
});
const file = (name: string, words = "x") => new File([words], name);
const choose = (label: string, f: File) => fireEvent.change(screen.getByLabelText(label), { target: { files: [f] } });

/** The desk with campaigns, and an `act` that answers like the mailroom does. */
function desk(campaigns: Campaign[], people: Prospect[] = [], patch: Partial<MailState> = {}, answers: Partial<Record<string, Partial<MailState> | Error>> = {}) {
  const state = mailState({ on: true, campaigns, me, ...patch });
  const act = vi.fn<MailAct>(async (op) => {
    const said = answers[op];
    if (said instanceof Error) throw said;
    return op === "prospect_letters" ? { ...state, letters: [{ id: "L1", kind: "cold", state: "sent", subject: "Hi", body: "What I wrote first", origin: "xenio", sent: 950 }] } : { ...state, campaign: { id: "K1", next_at: null, people }, ...said };
  });
  render(<MailDesk mail={state} act={act} />);
  fireEvent.click(screen.getByRole("tab", { name: /^Outreach/ }));
  return act;
}
const open = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

describe("a new campaign", () => {
  it("begins with what you want and a list, and says what is still missing", async () => {
    const act = desk([]);
    expect(screen.getByText(/Nothing goes out before you have read the first letters/)).toBeInTheDocument();
    open("New campaign");
    expect(screen.getByText(/2 facts for your letters, with cv.pdf, GitHub, your site/)).toBeInTheDocument();
    const go = screen.getByRole("button", { name: "Write the first letters" });
    expect(go).toBeDisabled();
    expect(go).toHaveAccessibleDescription("Still needed: what you want, who to write to.");
    fireEvent.change(screen.getByLabelText("What do you want from them?"), { target: { value: "A small prize for our hackathon" } });
    open("Or type them in");
    fireEvent.change(screen.getByLabelText(/Or type them, one on each line/), { target: { value: "Acme\n\nbolt.io" } });
    expect(screen.getByText("2 lines")).toBeInTheDocument();
    expect(screen.getByLabelText("Send cv.pdf with the first letter")).not.toBeChecked(); // a resume is for a job
    open(/How it goes out/);
    fireEvent.change(screen.getByLabelText("Follow-ups"), { target: { value: "1" } });
    fireEvent.click(screen.getByLabelText("Ask me before every single letter"));
    fireEvent.click(go);
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_new", expect.objectContaining({ goal: "A small prize for our hackathon", companies: "Acme\n\nbolt.io", follow: 1, each_first: true, per_day: 15, resume: false })));
    expect(act.mock.calls[0]![1]).not.toHaveProperty("attach");
  });

  it("reads your sheet, shows what each column holds, and sends only the columns you use", async () => {
    const act = desk([], [], {}, { sheet: { sheet: sheet({ tab: "HR list", examples: 3 }) } });
    open("New campaign");
    choose("Your sheet of companies", file("hr.xlsx", "PK"));
    expect(await screen.findByText("hr.xlsx")).toBeInTheDocument();
    expect(act).toHaveBeenCalledWith("sheet", { name: "hr.xlsx", data: btoa("PK") });
    expect(screen.getByText(/2 rows, 1 with an address. XENIO looks for the missing one on the web. From the tab “HR list”. The 3 example rows are left out./)).toBeInTheDocument();
    expect(screen.getByLabelText("Company Name is")).toHaveDisplayValue("Company");
    expect(screen.getByText("Acme, Bolt")).toBeInTheDocument();
    expect(screen.queryByLabelText("City is")).not.toBeInTheDocument();
    open("2 more columns are not used. Show them");
    fireEvent.change(screen.getByLabelText("City is"), { target: { value: "note" } });
    fireEvent.change(screen.getByLabelText("Company Name is"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Mail ID is"), { target: { value: "" } });
    expect(screen.getByRole("alert")).toHaveTextContent("Say which column holds the companies");
    fireEvent.change(screen.getByLabelText("What do you want from them?"), { target: { value: "A backend internship" } });
    expect(screen.getByRole("button", { name: "Write the first letters" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Company Name is"), { target: { value: "company" } });
    fireEvent.change(screen.getByLabelText("Mail ID is"), { target: { value: "address" } });
    expect(screen.getByLabelText("Send cv.pdf with the first letter")).toBeChecked(); // you ask for a job
    open("Write the first letters");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_new", expect.objectContaining({
      resume: true, companies: "", sheet: { kinds: ["company", "person", "address", "note"], rows: [["Acme", "Priya", "hr@acme.example", "Pune"], ["Bolt", "", "", "Delhi"]] } })));
  });

  it("says what is wrong with a file, and lets you take the sheet out again", async () => {
    const act = desk([], [], {}, { sheet: new Error("an old .xls cannot be read: save it as .xlsx") });
    open("New campaign");
    choose("Your sheet of companies", file("old.xls"));
    expect(await screen.findByRole("alert")).toHaveTextContent("save it as .xlsx");
    act.mockResolvedValueOnce(mailState({ sheet: sheet() }));
    choose("Your sheet of companies", file("hr.xlsx"));
    open(await screen.findByRole("button", { name: "Remove hr.xlsx" }).then(() => "Remove hr.xlsx"));
    expect(screen.getByRole("button", { name: "Upload your sheet" })).toBeEnabled();
  });

  it("gives you the sample sheet: opened on the Mac, a download elsewhere", async () => {
    const act = desk([], [], {}, { sample: { saved: "xenio-companies 2.xlsx" } });
    open("Get the sample sheet");
    expect(await screen.findByRole("status")).toHaveTextContent("xenio-companies 2.xlsx is in your Downloads and open.");
    expect(act).toHaveBeenCalledWith("sample");
  });

  it("downloads the sample sheet on the phone and on XENIO Cloud", () => {
    desk([], [], { server: undefined });
    const link = screen.getByRole("link", { name: "Get the sample sheet" });
    expect(link).toHaveAttribute("href", "/xenio-companies.xlsx");
    expect(link).toHaveAttribute("download", "xenio-companies.xlsx");
  });

  it("takes another PDF for this campaign only", async () => {
    const act = desk([]);
    open("New campaign");
    choose("A PDF", file("cv.exe"));
    expect(await screen.findByRole("alert")).toHaveTextContent("That is not a PDF");
    choose("A PDF", file("plan.pdf", "%PDF"));
    expect(await screen.findByText("plan.pdf")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("What do you want from them?"), { target: { value: "An internship" } });
    open("Or type them in");
    fireEvent.change(screen.getByLabelText(/Or type them/), { target: { value: "Acme" } });
    open("Write the first letters");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_new", expect.objectContaining({ attach: { name: "plan.pdf", data: btoa("%PDF") } })));
  });
});

describe("about you", () => {
  const nobody: Me = { about: "", links: { site: "", github: "", linkedin: "" }, resume: "", read: null, reads_pdf: true };

  it("reads your resume and links into facts that you can change, and keeps them", async () => {
    const read = { me: { ...me, linkedin: "" }, me_read: { about: me.about, sources: [{ what: "cv.pdf", ok: true, say: "151 words read" }, { what: "Your site", ok: false, say: "could not be read" }] } };
    const act = desk([], [], { me: nobody }, { me_read: read });
    open("New campaign");
    expect(screen.getByRole("button", { name: "Read them" })).toBeDisabled();
    choose("Your resume", file("cv.pdf", "%PDF"));
    expect(await screen.findByText("cv.pdf")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("GitHub"), { target: { value: "github.com/sam" } });
    fireEvent.change(screen.getByLabelText("LinkedIn"), { target: { value: "linkedin.com/in/sam" } });
    choose("Your LinkedIn profile", file("Profile.pdf", "%PDF"));
    expect(await screen.findByText("Profile.pdf")).toBeInTheDocument();
    open("Read them");
    const pdf = btoa("%PDF"), links = { site: "", github: "github.com/sam", linkedin: "linkedin.com/in/sam" };
    await waitFor(() => expect(act).toHaveBeenCalledWith("me_read", { links, resume: { name: "cv.pdf", data: pdf }, linkedin_pdf: { name: "Profile.pdf", data: pdf } }));
    expect(await screen.findByText("151 words read")).toBeInTheDocument();
    expect(screen.getByText("could not be read")).toBeInTheDocument();
    const facts = screen.getByLabelText(/What your letters may say about you/);
    expect(facts).toHaveValue(me.about);
    fireEvent.change(facts, { target: { value: "Only this" } });
    open("Keep it");
    await waitFor(() => expect(act).toHaveBeenCalledWith("me", expect.objectContaining({ about: "Only this" })));
  });

  it("never puts new facts over yours without your yes", async () => {
    const act = desk([campaign()], [], {}, { me_read: { me_read: { about: "Something new", sources: [] } } });
    open("Change");
    open("Read them again");
    await waitFor(() => expect(screen.getByLabelText(/What your letters may say about you/)).toHaveValue("Something new"));
    expect(act).not.toHaveBeenCalledWith("me", expect.anything());
    open("Back to the old facts");
    expect(screen.getByLabelText(/What your letters may say about you/)).toHaveValue(me.about);
    expect(screen.getByRole("button", { name: "Keep it" })).toBeDisabled();
  });

  it("says that a PDF is read on the Mac when it is not one", () => {
    desk([campaign()], [], { me: { ...me, reads_pdf: false }, server: undefined });
    open("Change");
    expect(screen.getByText(/PDFs are read on your Mac/)).toBeInTheDocument();
  });
});

describe("a Google Sheet", () => {
  const URL = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit?gid=7#gid=7";
  const followed = { name: "Bangalore outreach", tab: "Companies", url: URL, read: 990, problem: "", locked: false, added: 12, added_at: 900 };

  it("is read from its link, and goes with the campaign", async () => {
    const act = desk([], [], {}, { sheet: { sheet: sheet({ name: "Bangalore outreach", url: URL, gid: "7" }) } });
    open("New campaign");
    fireEvent.change(screen.getByLabelText("What do you want from them?"), { target: { value: "An internship" } });
    fireEvent.change(screen.getByLabelText(/Or a Google Sheet/), { target: { value: "https://example.com" } });
    open("Read it");
    expect(screen.getByRole("alert")).toHaveTextContent("not the link of a Google Sheet");
    fireEvent.paste(screen.getByLabelText(/Or a Google Sheet/), { clipboardData: { getData: () => ` ${URL}\n` } });
    expect(await screen.findByText(/looks into it every 10 minutes and takes the new companies too/)).toBeInTheDocument();
    expect(act).toHaveBeenCalledWith("sheet", { url: URL });
    open("Write the first letters");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_new", expect.objectContaining({
      link: { url: URL, gid: "7", name: "Bangalore outreach", tab: "", kinds: { "S.No": "", "Company Name": "company", HR: "person", "Mail ID": "address", City: "" } } })));
  });

  it("asks Google once when XENIO may not open it, and reads it by itself after that", async () => {
    const said = mailState({ on: true, campaigns: [], me });
    let may = false;
    const act = vi.fn<MailAct>(async (op) => {
      if (op === "sheet" && !may) throw new Error("XENIO may not open that sheet yet: allow it once, on Google's own page");
      return { ...said, ...(op === "sheet" ? { sheet: sheet({ url: URL, name: "Bangalore outreach" }) } : {}) };
    });
    const { rerender } = render(<MailDesk mail={said} act={act} />);
    fireEvent.click(screen.getByRole("tab", { name: /^Outreach/ }));
    open("New campaign");
    fireEvent.paste(screen.getByLabelText(/Or a Google Sheet/), { clipboardData: { getData: () => URL } });
    fireEvent.click(await screen.findByRole("button", { name: "Allow it with Google" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("allow"));
    may = true;
    rerender(<MailDesk mail={{ ...said, can_sheets: true }} act={act} />);
    expect(await screen.findByText("Bangalore outreach")).toBeInTheDocument();
  });

  it("shows when XENIO looked, what is wrong, and stops when you say so", async () => {
    const act = desk([campaign({ state: "running", sheet: followed })], [one()]);
    open(/Internships/);
    expect(screen.getByText(/12 new companies came in/)).toBeInTheDocument();
    open("Look now");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_sheet", { id: "K1" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Look now" })).toBeEnabled());
    open("Stop following Bangalore outreach");
    open("Stop following it");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_sheet", { id: "K1", off: true }));
    expect(promise(campaign({ sheet: followed }), { alone: true, hold_minutes: 3 })).toContain("Companies that are added to “Bangalore outreach” later get their letters the same way.");
  });

  it("gives a page to open as a link", () => {
    desk([campaign({ state: "running", sheet: { ...followed, problem: "open https://console.cloud.google.com/x?project=4 and press Enable" } })], [one()]);
    open(/Internships/);
    expect(screen.getByRole("link", { name: "this page" })).toHaveAttribute("href", "https://console.cloud.google.com/x?project=4");
  });
});

describe("a campaign", () => {
  it("says exactly what Start does", () => {
    const by_itself = { alone: true, hold_minutes: 3 };
    expect(promise(campaign(), by_itself)).toBe("XENIO writes to 3 companies, at most 15 a day on working days between 09:30 and 17:30, and fewer on the first days. Who stays quiet gets up to 2 follow-ups. These letters do not ask you again. "
      + "When a company answers, XENIO replies by itself if it surely knows the answer, and you have 10 minutes to stop it. Money, offers, promises and what it does not know wait for you.");
    expect(promise(campaign(), { alone: true, hold_minutes: 30 })).toContain("30 minutes to stop it");
    for (const said of [promise(campaign({ alone: false }), by_itself), promise(campaign(), { ...by_itself, alone: false })]) expect(said).toMatch(/When a company answers, the reply waits for your yes\.$/);
    expect(promise(campaign({ alone: false, each_first: true, follow: 0, weekdays: false, per_day: 10, attach: "cv.pdf", numbers: { ...numbers, reach: "6 people at 4 companies", wait: 2, looking: 1 } }), by_itself)).toBe(
      "XENIO writes to up to 6 people at 4 companies, at most 10 a day between 09:30 and 17:30. At one company it writes to one person first, and to a colleague only if the first stays quiet. cv.pdf goes with each first letter. There are no follow-ups. Every letter waits for your yes first. When a company answers, the reply waits for your yes.");
  });

  it("shows the first letters open, takes your words, and starts", async () => {
    const act = desk([campaign({ estimate: 4.2, spent: 0.4 })], [one(), one({ id: "P2", company: "Bolt", state: "needs", address: "", body: "", subject: "", why: "its website shows no shared address" })]);
    open(/Internships/);
    const text = await screen.findByLabelText("Letter to Acme");
    expect(screen.getByText("Cost so far less than ₹1, about ₹4.2 to come.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Keep my words" })).not.toBeInTheDocument();
    fireEvent.change(text, { target: { value: "My own words" } });
    open("Keep my words");
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect", { id: "P1", subject: "Internship at Acme", body: "My own words" }));
    fireEvent.change(screen.getByLabelText("How should the letters change?"), { target: { value: "Shorter" } });
    open("Write them again");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_again", { id: "K1", how: "Shorter" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Send one to me first" })).toBeEnabled());
    open("Send one to me first");
    expect(await screen.findByText("Sent to sam@example.com. Look at it in your inbox, then come back.")).toBeInTheDocument();
    expect(act).toHaveBeenCalledWith("campaign_try", { id: "K1" });
    open("Start");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_start", { id: "K1" }));
  });

  it("asks for your name first, right there", async () => {
    const settings = { ...mailState().settings, name: "" };
    const act = desk([campaign()], [one()], { settings });
    open(/Internships/);
    await screen.findByLabelText("Letter to Acme");
    expect(screen.queryByRole("button", { name: "Start" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign with this name" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Your name, for under the letters"), { target: { value: " Riya Sen " } });
    open("Sign with this name");
    await waitFor(() => expect(act).toHaveBeenCalledWith("settings", { name: "Riya Sen" }));
  });

  it("lets you say who a letter is for and which role, and write to a colleague now", async () => {
    const act = desk([campaign()], [one({ person: "Priya", role: "Backend intern" }), one({ id: "P2", person: "Rahul", state: "found", body: "", subject: "", waits_for: "Priya" })]);
    open(/Internships/);
    open(await screen.findByRole("button", { name: /Rahul/ }).then(() => /Rahul/));
    expect(screen.getByText("XENIO writes to Priya first, and to this one only if Priya stays quiet.")).toBeInTheDocument();
    open("Write to them now too");
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect", { id: "P2", anyway: true }));
    fireEvent.click(screen.getAllByRole("button", { name: "Change name or role" })[0]!);
    const about = within(screen.getByRole("form", { name: "What the letter to Acme should know" }));
    expect(about.getByRole("button", { name: "Write it again" })).toBeDisabled();
    fireEvent.change(about.getByLabelText("Role"), { target: { value: "Data intern" } });
    fireEvent.click(about.getByRole("button", { name: "Write it again" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect", { id: "P1", person: "Priya", role: "Data intern", note: "" }));
  });

  it("asks you for an address it could not find", async () => {
    const act = desk([campaign({ state: "running" })], [one({ state: "sent", step: 1, sent: 950, body: "" }), one({ id: "P2", company: "Bolt", state: "needs", address: "", body: "", subject: "", why: "its website shows no shared address" })]);
    open(/Internships/);
    fireEvent.click(await screen.findByRole("button", { name: /^Bolt/ }));
    expect(screen.getByText("Its website shows no shared address.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Where to write to Bolt"), { target: { value: "hi@bolt.example" } });
    open("Use this one");
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect", { id: "P2", address: "hi@bolt.example" }));
  });

  it("has the reply ready right at the company that answered, with your resume and the way to Gmail", async () => {
    const act = desk([campaign({ state: "running", numbers: { ...numbers, written: 2, answered: 1, interested: 1, needs: 0 }, today: "I wrote to 2 companies. Acme is interested." })],
      [one({ state: "answered", step: 1, stance: "yes", answer: "They want to talk on Tuesday.", sent: 950, answered: 990, body: "", thread: "t1" }), one({ id: "P2", company: "Bolt", state: "sent", step: 1, sent: 960, body: "" })],
      { waiting: [letter({ prospect: "P1", body: "Tuesday is fine.\nSam" })] });
    expect(screen.getByRole("tab", { name: /Inbox/ })).toHaveTextContent("1");
    expect(screen.getByRole("tab", { name: /Outreach/ })).toHaveTextContent("1");
    open(/Internships/);
    expect(await screen.findByText("I wrote to 2 companies. Acme is interested.")).toBeInTheDocument();
    const list = within(screen.getByRole("region", { name: "Companies" }));
    expect(await list.findByRole("button", { name: "Needs you 1" })).toHaveAttribute("aria-pressed", "true");
    expect(list.queryByText("Bolt")).not.toBeInTheDocument();
    expect(list.getByRole("button", { name: /^Acme/ })).toHaveTextContent("InterestedReply ready");
    expect(list.getByText("They want to talk on Tuesday.")).toBeInTheDocument();
    expect(list.getByRole("link", { name: "Open in Gmail" })).toHaveAttribute("href", "https://mail.google.com/mail/?authuser=sam%40example.com#all/t1");
    fireEvent.click(list.getByRole("button", { name: "Add cv.pdf" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("change", { id: "L1", attach: true }));
    fireEvent.click(await list.findByRole("button", { name: "Show what went out before" }));
    expect(list.getByText("What I wrote first")).toBeInTheDocument();
    await waitFor(() => expect(list.getByRole("button", { name: "Send" })).toBeEnabled());
    fireEvent.click(list.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("send", { id: "L1" }));
    fireEvent.click(list.getByRole("button", { name: "All 2" }));
    expect(list.getByText("Bolt")).toBeInTheDocument();
  });

  it("shows what XENIO answers by itself, and the interview that came of it, without asking you", async () => {
    const goes = Math.round(Date.now() / 1000) + 7 * 86400;
    const talk = agreed();
    const act = desk([campaign({ state: "running", numbers: { ...numbers, written: 3, answered: 3, talks: 2 } })],
      [one({ state: "answered", step: 1, stance: "question", answered: 990, body: "", thread: "t0" }), one({ id: "P2", company: "Bolt", state: "answered", step: 1, stance: "yes", answered: 991, body: "", date: talk }),
        one({ id: "P3", company: "Zeta", state: "answered", step: 1, stance: "yes", answered: 992, body: "", date: agreed({ id: "d3", title: "Call with Zeta", what: "Call", state: "ask", kept: false }) })],
      { waiting: [letter({ prospect: "P1", state: "holding", origin: "auto", send_at: goes, why: "" })] });
    expect(screen.getByRole("tab", { name: /Outreach/ })).toHaveTextContent("1"); // only the campaign's own
    open(/Internships/);
    const list = within(screen.getByRole("region", { name: "Companies" }));
    expect(await list.findByRole("button", { name: "Needs you 1" })).toBeInTheDocument(); // Zeta: shall it go into your calendar?
    expect(screen.getByText(/3 answered · 2 calls and interviews/)).toBeInTheDocument();
    fireEvent.click(list.getByRole("button", { name: "All 3" }));
    expect(list.getByRole("button", { name: /^Acme/ })).toHaveTextContent(/Has a questionAnswers .* at /);
    expect(list.getByRole("button", { name: /^Bolt/ })).toHaveTextContent("InterestedInterview Monday at 11 AM");
    fireEvent.click(list.getByRole("button", { name: /^Zeta/ }));
    fireEvent.click(list.getByRole("button", { name: "Put it in: Call with Zeta" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("date_in", { id: "d3" }));
  });

  it("says at the company what only you can do, until you have done it", async () => {
    const act = desk([campaign({ state: "running" })], [one({ state: "answered", step: 1, stance: "question", answered: 990, body: "", thread: "t1" })],
      { digest: digest({ needs: [need({ kind: "todo", do: "seen", id: "m1", title: "Send your transcript", text: "For Acme, due tomorrow." })] }) });
    open(/Internships/);
    expect(await screen.findByText("Send your transcript")).toBeInTheDocument();
    open("Done: Send your transcript");
    await waitFor(() => expect(act).toHaveBeenCalledWith("seen", { id: "m1" }));
  });

  it("asks before it takes an interview out of your calendar", async () => {
    const act = desk([campaign({ state: "running" })], [one({ state: "answered", step: 1, stance: "yes", answered: 990, body: "", date: agreed() })]);
    open(/Internships/);
    fireEvent.click(await screen.findByRole("button", { name: /^Acme/ }));
    expect(screen.getByRole("link", { name: "Join on meet.google.com" })).toHaveAttribute("href", "https://meet.google.com/abc-defg-hij");
    open("Take it out: Interview with Acme");
    expect(act).not.toHaveBeenCalledWith("date_out", expect.anything());
    open("Take it out of your calendar");
    await waitFor(() => expect(act).toHaveBeenCalledWith("date_out", { id: "d1" }));
  });

  it("takes more companies from a sheet", async () => {
    const act = desk([campaign({ state: "running" })], [one({ state: "sent", step: 1, sent: 950, body: "" })], {}, { sheet: { sheet: sheet() } });
    open(/Internships/);
    open("Add more");
    expect(screen.getByRole("button", { name: "Add them" })).toBeDisabled();
    choose("Your sheet of companies", file("hr.xlsx"));
    await screen.findByText("hr.xlsx");
    open("Add them");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_add", { id: "K1", companies: "", sheet: { kinds: ["company", "person", "address"], rows: [["Acme", "Priya", "hr@acme.example"], ["Bolt", "", ""]] } }));
  });

  it("changes the letters and the PDF of a running one", async () => {
    const act = desk([campaign({ state: "running", attach: "cv.pdf", attach_is: "me" })], [one({ state: "sent", step: 1, sent: 950, body: "" })]);
    open(/Internships/);
    open("Change what it says and when");
    fireEvent.click(screen.getByLabelText("Send cv.pdf with the first letter"));
    fireEvent.change(screen.getByLabelText("Anything about the text?"), { target: { value: "Short" } });
    open("Keep it");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_change", expect.objectContaining({ id: "K1", how: "Short", resume: false })));
  });

  it("pauses, and asks once more before it ends one", async () => {
    const act = desk([campaign({ state: "running" })], [one({ state: "sent", step: 1, sent: 950, body: "" })]);
    open(/Internships/);
    open("Pause");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_pause", { id: "K1" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Pause" })).toBeEnabled());
    open("End the campaign");
    expect(act).not.toHaveBeenCalledWith("campaign_end", expect.anything());
    open("End it");
    await waitFor(() => expect(act).toHaveBeenCalledWith("campaign_end", { id: "K1" }));
    await settle(async () => undefined);
  });

  it("a campaign letter in the queue names the company and lets you set its subject", async () => {
    const act = vi.fn<MailAct>(async () => mailState());
    render(<MailDesk mail={mailState({ on: true, waiting: [letter({ kind: "cold", company: "Acme", from: null, why: "“Internships”", subject: "Hello", attach: "cv.pdf" })] })} act={act} />);
    expect(screen.getByText("Acme")).toBeInTheDocument();
    expect(screen.getByText("First letter for “Internships”")).toBeInTheDocument();
    expect(screen.getByText("cv.pdf")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Leave it out" })).not.toBeInTheDocument(); // the campaign decides that
    fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "Mine" } });
    open("Send");
    await waitFor(() => expect(act).toHaveBeenCalledWith("send", expect.objectContaining({ id: "L1", subject: "Mine" })));
  });
});

describe("what works", () => {
  it("says which letters are answered, and nothing before a letter has gone", () => {
    desk([campaign({ state: "running" })], [], { digest: digest({ works: "Short letters are answered most: 8 of 40, against 1 of 40 for the others, so most of my letters are like that now." }) });
    expect(within(screen.getByRole("region", { name: "What works" })).getByText(/8 of 40, against 1 of 40/)).toBeInTheDocument();
  });
  it("is not there without letters", () => {
    desk([campaign()], [], { digest: digest({ works: "" }) });
    expect(screen.queryByRole("region", { name: "What works" })).toBeNull();
  });
});

describe("taking companies out of the list", () => {
  const people = [one({ id: "P1", company: "Acme", state: "bounced", step: 1, why: "this address does not exist (any more)" }), one({ id: "P2", company: "Bolt", state: "skipped" }), one({ id: "P3", company: "Cedar" })];
  const go = () => {
    const act = desk([campaign({ state: "running", started: 900 })], people);
    open(/Internships/);
    return act;
  };

  it("deletes one at a press, and undo brings it back", async () => {
    const act = go();
    fireEvent.click(await screen.findByRole("button", { name: /Came back or skipped 2/ }));
    fireEvent.click(screen.getByRole("button", { name: "Delete Acme" }));
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect_delete", { id: "K1", ids: ["P1"] }));
    expect(await screen.findByText(/Acme is deleted/)).toBeInTheDocument();
    open("Undo");
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect_delete", { id: "K1", ids: ["P1"], back: true }));
    await waitFor(() => expect(screen.queryByText(/is deleted/)).toBeNull());
  });

  it("says at the list when it did not work", async () => {
    desk([campaign({ state: "running", started: 900 })], people, {}, { prospect_delete: new Error("the server cannot be reached") });
    open(/Internships/);
    fireEvent.click(await screen.findByRole("button", { name: /Came back or skipped 2/ }));
    fireEvent.click(screen.getByRole("button", { name: "Delete Acme" }));
    const said = await screen.findByRole("alert");
    expect(said).toHaveTextContent(/cannot be reached/);
    expect(screen.getByRole("group", { name: "Which companies" }).compareDocumentPosition(said) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText(/is deleted/)).toBeNull();
  });

  it("asks before it deletes all of them, and never offers it for one that still gets a letter", async () => {
    const act = go();
    fireEvent.click(await screen.findByRole("button", { name: /^All 3/ }));
    expect(screen.queryByRole("button", { name: "Delete Cedar" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Came back or skipped 2/ }));
    open("Delete all 2");
    expect(act).not.toHaveBeenCalledWith("prospect_delete", expect.anything());
    open("Delete 2");
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect_delete", { id: "K1", ids: ["P1", "P2"] }));
    expect(await screen.findByText(/2 companies are deleted/)).toBeInTheDocument();
  });
});

describe("sending one letter yourself", () => {
  const running = () => [campaign({ state: "running", started: 900 })];
  it("goes with one press, as it stands on the screen, and says so right there", async () => {
    const bolt = one({ id: "P2", company: "Bolt", state: "found", body: "" });
    const act = desk(running(), [one(), bolt], { can_send: true }, { prospect_send: { campaign: { id: "K1", next_at: null, people: [one({ state: "sent", step: 1, body: "", sent: 990, next_at: 400_000 }), bolt] } } });
    open(/Internships/);
    fireEvent.click(await screen.findByRole("button", { name: /^Acme/ }));
    fireEvent.change(screen.getByLabelText("Letter to Acme"), { target: { value: "Hello, my words" } });
    open("Send now to Acme");
    await waitFor(() => expect(act).toHaveBeenCalledWith("prospect_send", { id: "P1", body: "Hello, my words" }));
    const card = (await screen.findByText("Sent to careers@acme.example.")).closest("li")!; // it has not jumped to another list
    expect(within(card).getByText(/a follow-up goes/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send now to Acme" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Bolt/ }));
    expect(screen.queryByRole("button", { name: "Send now to Bolt" })).toBeNull(); // no letter yet
  });
  it("says why it did not go in the very card, and keeps the letter", async () => {
    desk(running(), [one()], { can_send: true }, { prospect_send: new Error("nothing was sent. Your server runs an older XENIO") });
    open(/Internships/);
    fireEvent.click(await screen.findByRole("button", { name: /^Acme/ }));
    open("Send now to Acme");
    const said = await screen.findByRole("alert");
    expect(said).toHaveTextContent("Nothing was sent. Your server runs an older XENIO.");
    expect(said.closest("li")).toBe(screen.getByLabelText("Letter to Acme").closest("li"));
  });
  it("is off while XENIO may not send", async () => {
    desk(running(), [one()], { can_send: false });
    open(/Internships/);
    fireEvent.click(await screen.findByRole("button", { name: /^Acme/ }));
    expect(screen.getByRole("button", { name: "Send now to Acme" })).toBeDisabled();
  });
});

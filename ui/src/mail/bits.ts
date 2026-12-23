/** Small things the mail pages share. */
import type { Upload } from "./types";

export const iso = (at: number | null | undefined) => (at ? new Date(at * 1000).toISOString() : null);
export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const lines = (text: string) => text.split("\n").filter((l) => l.trim()).length;

/** "at 4:30 PM", "tomorrow at 8:30 AM", "Mon, 28 Dec at 9:00 AM" */
export function soon(at: number): string {
  const then = new Date(at * 1000), days = Math.round((new Date(then).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86_400_000);
  const clock = then.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return `${days === 0 ? "" : days === 1 ? "tomorrow " : `${then.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })} `}at ${clock}`;
}

/** What the model costs. Letters cost paise, so small sums say so instead of "₹0". */
export const rupees = (n: number) => (n > 0 && n < 1 ? "less than ₹1" : `₹${n < 10 ? Number(n.toFixed(1)) : Math.round(n)}`);

export const MAX_FILE = 2_500_000; // written out as text it just fits through the phone's door

/** A file as the mailroom takes it: its name and its bytes. Fails in words fit to show. */
export async function upload(file: File, only?: "pdf"): Promise<Upload> {
  if (only === "pdf" && !file.name.toLowerCase().endsWith(".pdf")) throw new Error("That is not a PDF. Save it as a PDF first.");
  if (file.size > MAX_FILE) throw new Error("That file is too big: at most 2.5 MB.");
  return new Promise((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done({ name: file.name, data: String(reader.result).split(",")[1] ?? "" });
    reader.onerror = () => fail(new Error("That file could not be read."));
    reader.readAsDataURL(file);
  });
}

/** A conversation in Gmail, in the right account. */
export const inGmail = (account: string, thread: string) => `https://mail.google.com/mail/?authuser=${encodeURIComponent(account)}#all/${encodeURIComponent(thread)}`;

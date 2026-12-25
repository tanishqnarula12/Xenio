// Where you are on XENIO Cloud's page: XENIO itself, or one of the places behind its menu. Going back on the phone goes back here too.
export const PLACES = ["menu", "today", "plan", "reminders", "messages", "mail", "interviews", "said", "chats", "app"] as const;
export type Place = "" | "chat" | (typeof PLACES)[number];

const told = () => window.dispatchEvent(new Event("xenio:place"));
export const place = (): Place => PLACES.find((p) => location.hash === `#${p}`) ?? (chatId() ? "chat" : "");
/** The chat that is open to read. */
export const chatId = (): string => /^#chat\/(\w+)$/.exec(location.hash)?.[1] ?? "";
export function onPlace(w: () => void): () => void {
  const all = ["hashchange", "popstate", "xenio:place"];
  all.forEach((e) => window.addEventListener(e, w));
  return () => all.forEach((e) => window.removeEventListener(e, w));
}
export function openChat(id: string): void {
  history.pushState({ inside: true }, "", `#chat/${id}`);
  told();
}
export type Door = Exclude<Place, "chat">;
export function go(to: Door): void {
  history.pushState({ inside: true }, "", `#${to}`);
  told();
}
export function home(): void {
  history.replaceState(null, "", location.pathname);
  told();
}
/** Out of a place: to where you came from, or to XENIO when this address was opened by itself. */
export function back(): void {
  if ((history.state as { inside?: boolean } | null)?.inside) history.back(); else home();
}

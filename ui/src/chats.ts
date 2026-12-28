/** The three parts of the list of chats, on the Mac and on the phone: your own, those in which XENIO worked on your screen, and your evening calls. */
export type ChatKind = "chat" | "phantom" | "reflex" | "evening";
export type ChatPart = "chat" | "reflex" | "evening";

export const PARTS: readonly { id: ChatPart; name: string; what: string; none: string }[] = [
  { id: "chat", name: "Chats", what: "Your chats", none: "Your chats will be kept here." },
  { id: "reflex", name: "Reflex", what: "Reflex and Phantom Mode", none: "What XENIO does on your screen, with Reflex or in Phantom Mode, comes here." },
  { id: "evening", name: "Evening", what: "Evening calls", none: "Your evening calls will be kept here." },
];
/** Where a chat stands; one from an older XENIO is an ordinary one. */
export const partOf = (kind?: string): ChatPart => (kind === "phantom" || kind === "reflex" ? "reflex" : kind === "evening" ? "evening" : "chat");

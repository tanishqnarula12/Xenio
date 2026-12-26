/** XENIO's screens were written for a Mac. On Windows and Linux "your Mac" is "your PC" and "your computer": said here, once, on the finished page, so
    that no screen has to know. What people wrote (chats, mail, notes, code) is never touched. On a Mac nothing of this runs. */

const PHRASE = /\b(your|this|the|a)( own)? Mac\b/gi;
const THEIRS = ".msg, .msg-mine, .rich__quote, .memory-entry__text, .lesson-section, .notes__body, .wire, .ml-letter, .ml-write__body, .td-mail__body, .td-ev__body, .wr-msg__body, .wr-verdict__text, .mt-line__text, .wb-item__text, .cl-said, [data-theirs], pre, code, textarea, input, script, style";
const LABELS = ["aria-label", "title", "placeholder"];

const HINT = /Mac|macOS|Keychain|Finder|[⌘⌥]/;

export function inWords(text: string, name: string): string {
  const pc = name === "PC";
  return text
    .replace(/\b(your|this|the) Mac's Keychain\b/gi, "$1 Keychain")
    .replace(/\b(your|the) Keychain\b/gi, pc ? "Windows' Credential Manager" : "$1 keyring")
    .replace(PHRASE, (_all, whose: string, own?: string) => `${whose}${own ?? ""} ${name}`)
    .replace(/\bShow in Finder\b/g, "Show in its folder")
    .replace(/\bmacOS\b/g, pc ? "Windows" : "your system")
    .replace(/⌘⇧↵/g, "Ctrl+Shift+Enter").replace(/⌘↵/g, "Ctrl+Enter").replace(/⌘(?=\S)/g, "Ctrl+");
}

export function computerOf(platform: string): string {
  return platform === "win32" ? "PC" : platform.startsWith("linux") ? "computer" : "";
}

function fix(node: Node, name: string): void {
  if (node.nodeType === Node.TEXT_NODE) {
    const said = node.nodeValue ?? "";
    if (!HINT.test(said) || node.parentElement?.closest(THEIRS)) return;
    const now = inWords(said, name);
    if (now !== said) node.nodeValue = now;
    return;
  }
  if (!(node instanceof Element) || node.closest(THEIRS)) return;
  for (const label of LABELS) {
    const said = node.getAttribute(label);
    if (said && HINT.test(said)) node.setAttribute(label, inWords(said, name));
  }
  node.childNodes.forEach((child) => fix(child, name));
}

/** Starts it for this page; gives back how to stop. */
export function sayComputer(platform: string, root: Element = document.body): () => void {
  const name = computerOf(platform);
  if (!name) return () => undefined;
  document.documentElement.dataset.platform = platform === "win32" ? "windows" : "linux";
  fix(root, name);
  const watch = new MutationObserver((changes) => {
    for (const c of changes) {
      if (c.type === "childList") c.addedNodes.forEach((n) => fix(n, name));
      else fix(c.target, name);
    }
  });
  watch.observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: LABELS });
  return () => watch.disconnect();
}

// Home shows what is being said the way a film does: a line or two under the figure, gone soon after. The conversation
// itself, with its pictures, code and links, is on the Chat page.

/** An answer's markdown as plain words. Code, tables and pictures are left out: they are in the chat. */
export function plainWords(text: string): string {
  return text
    .replace(/```[\s\S]*?(```|$)/g, " ")
    .replace(/^\s*\|.*$/gm, " ")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+/gm, "")
    .replace(/(\*\*|__|`)/g, "")
    .replace(/(^|\s)[*_](\S[^*_\n]*)[*_](?=\W|$)/g, "$1$2")
    .replace(/\s+/g, " ")
    .trim();
}

/** The newest words of a line still being said, from the start of a word. */
export function latestWords(text: string, room = 170): string {
  if (text.length <= room) return text;
  const tail = text.slice(-room);
  return `…${tail.slice(tail.indexOf(" ") + 1)}`;
}

/** How long a finished line stays: long enough to read it, never for ever. */
export function readingTime(text: string): number {
  return Math.min(30_000, 6000 + text.length * 45);
}

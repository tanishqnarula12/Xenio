import { Brain } from "lucide-react";
import { useState, type FormEvent } from "react";

/**
 * "Explain it back" after an Accepted (2026-12-11: "tell what we have to write here so user can understand what actually he wanted to
 * write"). One empty box asked for everything at once; now the three things XENIO's check actually looks for (app/teacher/dsa.py
 * explain: the key idea, why it gives the right answer, a Big-O that matches the code) are three short questions, each with a sentence
 * starter. They are sent as one text, labelled, so the check reads them as before.
 */

const PARTS = [
  { key: "idea", label: "The key idea", help: "In a sentence or two, what does your code do? Name the trick: the data structure or pattern, and what it lets you do quickly.",
    starter: "I used … so that …" },
  { key: "why", label: "Why it gives the right answer", help: "Why can't it miss an answer or count one twice? Mention a case a simpler approach gets wrong (duplicates, an empty input, negatives…).",
    starter: "It's correct because …" },
  { key: "speed", label: "How fast it is", help: "Time and space in Big-O, and the reason: which loop or structure decides it.",
    starter: "Time O(…) because …  Space O(…) because …" },
] as const;

type Key = (typeof PARTS)[number]["key"];
const MIN_EACH = 8;

export function joinParts(parts: Record<Key, string>): string {
  return PARTS.map((p) => `${p.label}: ${parts[p.key].trim()}`).join("\n");
}

export function ExplainBack({ id, busy, onText, onSubmit, onPasteBlocked, pasteMax }: {
  id: string; busy: boolean; onText: (text: string) => void; onSubmit: (e: FormEvent) => void; onPasteBlocked: () => void; pasteMax: number;
}) {
  const [parts, setParts] = useState<Record<Key, string>>({ idea: "", why: "", speed: "" });
  const missing = PARTS.filter((p) => parts[p.key].trim().length < MIN_EACH);
  const total = PARTS.reduce((n, p) => n + parts[p.key].trim().length, 0);
  const ready = missing.length === 0 && total >= 30;
  const set = (key: Key, value: string) => {
    const next = { ...parts, [key]: value };
    setParts(next);
    onText(joinParts(next));
  };
  return (
    <form className="px-explain" onSubmit={onSubmit} aria-label="Explain your solution">
      <div className="px-explain__head">
        <p><Brain size={16} aria-hidden="true" /> <strong>Explain it back</strong> <span className="px-explain__xp">+5 XP</span></p>
        <p className="meta">Show you understood it, not only that it passed. Three short answers in your own words: XENIO checks the idea, why it's
          right, and that your Big-O matches your code. Plain words are fine.</p>
      </div>
      <ol className="px-explain__parts">
        {PARTS.map((p, i) => (
          <li key={p.key} className="px-explain__part">
            <label htmlFor={`${id}-${p.key}`}><span className="px-explain__n" aria-hidden="true">{i + 1}</span> {p.label}</label>
            <p className="meta" id={`${id}-${p.key}-help`}>{p.help}</p>
            <textarea id={`${id}-${p.key}`} rows={2} value={parts[p.key]} aria-describedby={`${id}-${p.key}-help`} placeholder={p.starter}
              onChange={(e) => set(p.key, e.target.value)}
              onPaste={(e) => { if (e.clipboardData.getData("text").length > pasteMax) { e.preventDefault(); onPasteBlocked(); } }} />
          </li>
        ))}
      </ol>
      <div className="px-explain__foot">
        <button type="submit" className="btn btn--secondary" disabled={busy || !ready}>{busy ? "Reading…" : "Check my understanding"}</button>
        {!ready && <span className="meta">{missing.length ? `Still to answer: ${missing.map((p) => p.label.toLowerCase()).join(", ")}` : "Say a little more"}</span>}
      </div>
    </form>
  );
}

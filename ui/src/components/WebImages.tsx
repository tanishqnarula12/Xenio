import { ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import type { WebImage } from "../api/types";
import { Lightbox } from "../images/ImageCard";
import { useOptionalApp } from "../state/context";
import { safeUrl } from "./RichText";

/**
 * Real pictures in an answer (2026-12-07: "get the photos from online ... where required"). The model writes what to look
 * for, never an address, in an ```images block: one search per line, optionally "| a caption". XENIO finds them on
 * Wikimedia Commons or Openverse (openly licensed) and each one says where it came from. Nothing found: nothing shown, never a guess.
 */

export interface PictureAsk { query: string; caption: string }

const MAX_ASKS = 3;
const MAX_SHOWN = 3;

/** A file name written as a search ("File:Jensen_Huang_NVIDIA_CEO.jpg") becomes the words in it. */
export function searchWords(query: string): string {
  return query.trim().replace(/^file:\s*/i, "").replace(/\.(?:jpe?g|png|svg|webp|gif|tiff?)$/i, "").replace(/[_]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 120);
}

export function parseAsks(source: string): PictureAsk[] {
  return source.split("\n").map((line) => line.trim().replace(/^[-*\d.)\s]+/, "")).filter(Boolean).slice(0, MAX_ASKS).map((line) => {
    const [query, ...rest] = line.split("|");
    return { query: searchWords(query!), caption: rest.join("|").trim().slice(0, 200) };
  }).filter((a) => a.query);
}

interface Shown { image: WebImage; caption: string }

function Picture({ shown }: { shown: Shown }) {
  const ctx = useOptionalApp();
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [big, setBig] = useState(false);
  const { image, caption } = shown;
  useEffect(() => {
    if (!ctx) return;
    const control = new AbortController();
    let made: string | null = null;
    ctx.app.api.webImageFile(image.id, control.signal).then((raw) => { made = URL.createObjectURL(new Blob([raw])); setUrl(made); }, () => setFailed(true));
    return () => { control.abort(); if (made) URL.revokeObjectURL(made); };
  }, [ctx, image.id]);
  if (failed) return null;
  const source = safeUrl(image.source);
  const site = image.site || "Wikimedia Commons";
  const host = source ? new URL(source).hostname.replace(/^www\./, "") : "";
  const ratio = image.width && image.height ? `${image.width} / ${image.height}` : "4 / 3";
  return (
    <figure className="webpic">
      <div className="webpic__stage">
      <button type="button" className="webpic__frame" style={{ aspectRatio: ratio }} onClick={() => url && setBig(true)} aria-label={`Show larger: ${caption || image.title}`} disabled={!url}>
        {url ? <img src={url} alt={caption || image.title} /> : <span className="webpic__loading" aria-hidden="true" />}
      </button>
      {source && url && <a className="webpic__source" href={source} target="_blank" rel="noopener noreferrer" aria-label={`Source: ${image.title} on ${site}`}>{host}<ExternalLink size={11} aria-hidden="true" /></a>}
      </div>
      <figcaption className="webpic__caption">
        {caption && <span className="webpic__text">{caption}</span>}
        <span className="webpic__credit">
          {source ? <a href={source} target="_blank" rel="noopener noreferrer">{image.title}<ExternalLink size={11} aria-hidden="true" /></a> : image.title}
          {` · ${site}`}{image.license ? ` · ${image.license}` : ""}{image.author ? ` · ${image.author}` : ""}
        </span>
      </figcaption>
      {big && url && <Lightbox className="lightbox--paper" url={url} alt={caption || image.title} onClose={() => setBig(false)} />}
    </figure>
  );
}

export function WebImages({ source }: { source: string }) {
  const ctx = useOptionalApp();
  const [shown, setShown] = useState<Shown[] | null>(null);
  useEffect(() => {
    if (!ctx) return;
    const asks = parseAsks(source);
    const control = new AbortController();
    Promise.all(asks.map((ask) => ctx.app.api.webImages(ask.query, control.signal).then((r) => r.images, () => [] as WebImage[]))).then((found) => {
      const seen = new Set<string>();
      const out: Shown[] = [];
      const each = asks.length === 1 ? 2 : 1;  // one search: its best two; several: the best of each
      found.forEach((images, k) => {
        images.filter((im) => !seen.has(im.id)).slice(0, each).forEach((image) => { seen.add(image.id); out.push({ image, caption: asks[k]!.caption }); });
      });
      if (!control.signal.aborted) setShown(out.slice(0, MAX_SHOWN));
    });
    return () => control.abort();
  }, [ctx, source]);
  if (!ctx || (shown && !shown.length)) return null;
  if (!shown) return <div className="webpics webpics--loading" aria-busy="true"><p className="meta">Finding pictures…</p></div>;
  return (
    <div className={`webpics webpics--${Math.min(shown.length, 3)}`}>
      {shown.map((s) => <Picture key={s.image.id} shown={s} />)}
    </div>
  );
}

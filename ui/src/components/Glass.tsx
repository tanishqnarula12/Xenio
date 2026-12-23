/** The liquid glass inside a button or link with the class "glass": a lens over what is behind it, and a lit rim (app.css).
 *  After the 21st.dev "Liquid Glass Button" (THIRD_PARTY_NOTICES.md). Its SVG bend is left out: only Chromium runs an SVG
 *  filter on a backdrop, and XENIO's own window is Safari's engine. */
export function Glass() {
  return (
    <>
      <span className="glass__lens" aria-hidden="true" />
      <span className="glass__rim" aria-hidden="true" />
    </>
  );
}

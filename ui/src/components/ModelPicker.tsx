/** XENIO's brain, chosen in the chat. Measured models first, with their real times; then today's free ones. */
import { Cpu } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { ModelCatalog, ModelOption } from "../api/types";
import { useApp, useAppState } from "../state/context";

const label = (m: ModelOption) =>
  `${m.label} · ${m.provider}${m.seconds ? ` · ~${m.seconds}s` : ""}${m.expires ? " · free, may expire" : ""}`;

export function ModelPicker() {
  const { app } = useApp();
  const [cat, setCat] = useState<ModelCatalog | null>(null);
  const [busy, setBusy] = useState(false);
  const changed = useAppState((s) => s.modelChanged);
  const load = useCallback(() => void app.api.models().then(setCat).catch(() => {}), [app]);
  useEffect(() => { load(); }, [load, changed]);
  if (!cat) return null;
  const all = [...cat.measured, ...cat.more];
  const inUse = cat.in_use || cat.current;
  const known = all.some((m) => m.id === inUse);
  const pick = async (id: string) => {
    if (!id || id === inUse) return;
    setBusy(true);
    try { setCat(await app.api.chooseModel(id)); }
    catch (error) { app.store.notify({ tone: "danger", title: "Model", message: error instanceof Error ? error.message : String(error) }); }
    finally { setBusy(false); }
  };
  return (
    <label className="model-pick" title="The model XENIO thinks with. Measured on this Mac; free ones can be withdrawn, and XENIO then switches by itself.">
      <Cpu size={13} aria-hidden="true" />
      <select aria-label="Model" value={known ? inUse : ""} disabled={busy} onChange={(e) => void pick(e.target.value)}>
        {!known && <option value="">{inUse.split(":").slice(-2).join(":") || "Hermes default"}</option>}
        <optgroup label="Measured on your Mac">{cat.measured.map((m) => <option key={m.id} value={m.id}>{label(m)}</option>)}</optgroup>
        {cat.more.length > 0 && <optgroup label="More free models (not measured)">{cat.more.map((m) => <option key={m.id} value={m.id}>{label(m)}</option>)}</optgroup>}
      </select>
    </label>
  );
}

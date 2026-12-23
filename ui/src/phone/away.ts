// Where to go when the Mac does not answer: the address of XENIO Cloud, kept on this phone for the page that shows then (public/away.js).
const KEY = "xenio.cloud", ADDRESS = /^https:\/\/xenio-cloud[a-z0-9-]*\.[a-z0-9.-]+\.ts\.net\/$/;

export function cloudAddress(): string {
  try { const kept = localStorage.getItem(KEY) ?? ""; return ADDRESS.test(kept) ? kept : ""; } catch { return ""; }
}

export function rememberCloud(address: string): void {
  try {
    if (ADDRESS.test(address)) localStorage.setItem(KEY, address);
    else if (!address) localStorage.removeItem(KEY);
  } catch { /* private mode: the page then only says that the Mac is away */ }
}

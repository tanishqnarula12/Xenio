// The Mac does not answer: XENIO Cloud does, when there is one (its address is kept by src/phone/away.ts). Once it has answered it opens by itself;
// but if you came back from it a moment ago, only when you press the button.
try {
  const address = localStorage.getItem("xenio.cloud") || "", LATELY = 30 * 60_000;
  if (/^https:\/\/xenio-cloud[a-z0-9-]*\.[a-z0-9.-]+\.ts\.net\/$/.test(address)) {
    const go = document.getElementById("cloud");
    go.href = address;
    go.hidden = false;
    document.getElementById("more").hidden = false;
    document.getElementById("again").className = "quiet";
    if (Date.now() - Number(sessionStorage.getItem("xenio.went") || 0) > LATELY) {
      fetch(`${address}favicon.svg`, { mode: "no-cors", cache: "no-store" }).then(() => { sessionStorage.setItem("xenio.went", String(Date.now())); location.href = address; }, () => {});
    }
  }
} catch { /* then the page stays as it is */ }

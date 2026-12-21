// Verweise ins Netz öffnen immer in einem neuen Tab (HELF-537, Nutzer 21.12.2026: "Links immer in neuem Tab öffnen, wenn
// es externe sind"); Wege der App bleiben im selben Fenster. Ein Wächter für die ganze App, damit kein Teil (Artikeltext
// der Quelle, Randspalte, Bibliothek) es selbst regeln muss. Er greift vor dem Folgen des Verweises und setzt nur das Ziel.

/** ob die Adresse aus der App hinausführt (anderer Ursprung, nur http und https) */
export function istFremd(href: string, hier: string = location.href): boolean {
  try {
    const url = new URL(href, hier);
    return (url.protocol === "http:" || url.protocol === "https:") && url.origin !== new URL(hier).origin;
  } catch {
    return false;
  }
}

function setzen(e: Event): void {
  const a = (e.target as Element | null)?.closest?.("a[href]");
  if (!(a instanceof HTMLAnchorElement) || a.hasAttribute("download") || !istFremd(a.href)) return;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
}

/** für Klick, Mittelklick und Tastatur (Enter löst click aus) */
export function fremdeVerweiseImNeuenTab(): () => void {
  document.addEventListener("click", setzen, true);
  document.addEventListener("auxclick", setzen, true);
  return () => {
    document.removeEventListener("click", setzen, true);
    document.removeEventListener("auxclick", setzen, true);
  };
}

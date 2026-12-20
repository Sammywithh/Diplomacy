# DESIGN_RULES.md — Anti-AI-Slop UI Specification (Diplomacy)

## 1. Leitbild: Taktische Kartografie statt SaaS-Dashboard
Die Anwendung ist ein präzises, rundenbasiertes Brettspiel-Werkzeug – kein Startup-Dashboard und keine Landingpage.
- **Ästhetik:** Dunkel, matt, monochromatisch, hohe Informationsdichte, messerscharfe 1px-Linien (inspiriert von moderner Militärkartografie, Lichess-Funktionalität und klassischen Lagekarten).
- **Farb-Hierarchie:** Das UI-Chrome (Leisten, Panels, Buttons, Modals) bleibt streng monochromatisch. **Farbe gehört fast ausschließlich auf die Karte** (die 7 Großmächte, Versorgungszentren, Einheiten, Zugpfeile).

---

## 2. Harte Verbote (Anti-AI-Slop Blacklist)
Jeder Verstoß gegen diese Liste gilt im Review/Verifier als Bug und muss sofort korrigiert werden:

1. **Null Emojis:** Keine Emojis oder Smileys in Buttons, Überschriften, Statusmeldungen, Fehlermeldungen, Platzhaltern oder Tooltips. Ausschließlich präzise, einfarbige SVG-Icons (16px, `stroke-width: 1.5`).
2. **Keine KI-Standard-Farbverläufe:** Verbot von Lila/Indigo/Violett/Cyan-Verläufen (`from-indigo-500 to-purple-600`), Neon-Akzenten, „Glow“-Effekten (`box-shadow` mit Farbe) oder Hintergrund-Blobs.
3. **Kein Glassmorphismus:** Kein `backdrop-filter: blur(...)` auf Panels oder Overlays. Alle Flächen sind deckend oder nutzen eine klare, matte Trennung.
4. **Keine schwebenden SaaS-Karten:** Keine ineinander verschachtelten Boxen mit riesigem Padding (`p-6`/`p-8`), weichen Schlagschatten (`shadow-xl`) und runden Pillen-Ecken (`rounded-2xl`, `rounded-full` bei Buttons). Maximaler Border-Radius: `2px` bis `4px` (für Panels `0px`).
5. **Kein bunter Tag-/Badge-Salat:** Keine regenbogenfarbenen Status-Pills pro Zeile. Statusinformationen werden typografisch (Monospace, Kontrast, dezenter Punkt) dargestellt.
6. **Kein Marketing- oder Chat-Fülltext:** Keine Begrüßungsbanner („Willkommen Kommandant! Bereit Europa zu erobern?“), keine erklärenden Sub-Headlines unter jedem Titel, keine leeren „Hero Sections“ in der Lobby. Direkt nutzbare Formulare und Bedienelemente.
7. **Keine dekorativen Animationen:** Kein `animate-pulse`, kein `animate-bounce`, kein Hover-Hochspringen (`hover:-translate-y-1`), keine Konfetti- oder Partikeleffekte. Übergänge sind kurz und mechanisch (maximal `120ms ease-out`) – einzige Ausnahme: saubere Zug-Auflösungs-Transition auf der Karte.
8. **Kein Tailwind-Default-Look:** Nicht blind `bg-slate-900` + `bg-blue-600` + `rounded-lg` stapeln. Strikt die unten definierten CSS-Variablen verwenden.

---

## 3. Strikte Farb-Tokens (`tokens.css`)

```css
:root {
  /* UI Chrome — streng monochromatisch, matt */
  --bg-canvas: #0D0F12;       /* Hintergrund / Karten-Viewport */
  --bg-surface: #14171C;      /* Sidebars, Topbar, Panels */
  --bg-elevated: #1B1F26;     /* Aktive Zeilen, Kontextmenü, Inputs */
  --bg-hover: #232831;        /* Hover-Zustand für klickbare Zeilen/Buttons */

  --border-subtle: #252A33;   /* 1px Trennlinien */
  --border-strong: #3A4250;   /* Fokussierte Inputs, aktive Rahmen */

  --text-primary: #E6E8EB;    /* Haupttext */
  --text-secondary: #98A0AB;  /* Labels, Metadaten */
  --text-muted: #5F6773;      /* Auto-Hold, deaktivierte Aktionen */

  /* Funktionale Akzente (extrem sparsam einsetzen) */
  --accent-primary: #E6E2D8;  /* Primär-Button (mattes Pergament/Off-White) */
  --accent-primary-fg: #0D0F12;
  --status-warn: #C59B43;     /* Warnung / Unvollständig / Pending */
  --status-danger: #B84A4A;   /* Fehler / Verdrängung / Abbruch */
  --status-ok: #5B8C67;       /* Bereit / Gespeichert */

  /* Karte (gedeckte historische Kartografie-Töne, nicht übersättigt) */
  --map-sea: #131921;
  --map-land-neutral: #22262C;
  --map-border: #0B0D10;

  /* 7 Großmächte (nur für Karte & kleine 8px-Indikatoren im Panel) */
  --power-england: #3B608C;
  --power-france: #5D8AA8;
  --power-germany: #5C646D;
  --power-italy: #4E7A5B;
  --power-austria: #9E4747;
  --power-russia: #7D5A82;
  --power-turkey: #B38A3E;
}
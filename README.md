# Compare Dashboard for Claude

Ein lokales Dashboard, das die Claude-Code-Konfiguration **aller deiner Projekte** auf einen Blick zeigt und vergleicht: Rechte (`allow` / `ask` / `deny`), Hooks, weitere Einstellungen, Plugins, Skills, Agents, MCP-Server und `.md`-Dateien wie `CLAUDE.md`.

- **Konflikte finden:** Wo weicht ein Projekt von den globalen Rechten ab, was ist wirkungslos, was riskant – und ist das gewollt?
- **Hooks verstehen:** alle Hooks mit Kurzbeschreibung in einfacher Sprache; per Klick in andere Projekte kopieren oder verschieben.
- **Fehler in der Ablage erkennen:** Settings-Dateien, die Claude Code gar nicht liest (falscher Ordner oder Name) – und sie mit einem Klick richtig ablegen.
- **Sicher:** läuft nur auf deinem Rechner, keine Abrufe nach außen, Hooks werden nie ausgeführt. Geändert wird nur nach Vorschau und Zustimmung, mit Sicherung und „Rückgängig“.

Ohne Installation von Zusatzpaketen – nur Python. Für Windows, macOS und Linux.

[![Tests](https://github.com/AIPilot2026/Compare-Dashboard-for-Claude/actions/workflows/tests.yml/badge.svg)](https://github.com/AIPilot2026/Compare-Dashboard-for-Claude/actions/workflows/tests.yml)

> **Inoffizielles Community-Projekt.** Nicht von Anthropic entwickelt, geprüft oder unterstützt. „Claude“ ist eine Marke von Anthropic.

![Übersicht: alle Projekte mit Konflikten, Risiken und offenen Befunden im Vergleich zu Global](docs/screenshots/01-uebersicht.png)

## Screenshots

Alle Bilder zeigen die mitgelieferten Beispieldaten (`python dashboard.py --demo`).

| | |
|---|---|
| ![Befunde eines Projekts mit Erklärung und Korrekturvorschlag](docs/screenshots/02-projekt-befunde.png) | ![Rechte-Übersicht: alle Rechte aller Projekte nebeneinander](docs/screenshots/03-rechte-uebersicht.png) |
| **Befunde eines Projekts** – was abweicht, warum und wie es sich beheben lässt | **Rechte-Übersicht** – alle Rechte aller Projekte nebeneinander |
| ![Hooks-Übersicht mit Kurzbeschreibung und Hinweis auf nicht gelesene Dateien](docs/screenshots/04-hooks.png) | ![Hook in andere Projekte kopieren oder verschieben](docs/screenshots/05-hook-kopieren.png) |
| **Hooks** – was jeder Hook tut, wann er läuft, mit Filtern und Hinweis auf nicht gelesene Dateien | **Hook kopieren oder verschieben** – Ziele wählen, Vorschau, dann erst schreiben |
| ![Falsch abgelegte Settings-Datei richtig ablegen – mit Rückfrage](docs/screenshots/06-richtig-ablegen.png) | |
| **Richtig ablegen** – falsch abgelegte Settings-Datei nach Rückfrage verschieben | |

---

## Inhalt

- [Screenshots](#screenshots)
- [Was das Dashboard kann](#was-das-dashboard-kann)
- [Voraussetzungen](#voraussetzungen)
- [Start](#start)
- [Ersteinrichtung und Ablageorte](#ersteinrichtung-und-ablageorte)
- [Bedienung](#bedienung)
- [Was erkannt wird](#was-erkannt-wird)
- [Korrekturen](#korrekturen)
  - [Falsch abgelegte Settings-Datei richtig ablegen](#falsch-abgelegte-settings-datei-richtig-ablegen)
  - [Hooks kopieren und verschieben](#hooks-kopieren-und-verschieben)
- [Datenschutz und Sicherheit](#datenschutz-und-sicherheit)
- [Welche Dateien gelesen werden](#welche-dateien-gelesen-werden)
- [Eigene Daten und Entfernen](#eigene-daten-und-entfernen)
- [Grenzen](#grenzen)
- [Für Entwickler](#für-entwickler)
- [Mitwirken](#mitwirken)
- [Lizenz](#lizenz)

---

## Was das Dashboard kann

- **Abweichungs-Tabelle** auf der Startseite: eine Zeile je Projekt mit Ampel, wirksamem Modus und der Zahl offener Abweichungen je Art – sortierbar, filterbar, bei vielen Projekten mit Suche
- **Konflikte erkennen:** Widersprüche, wirkungslose Regeln, Überlappungen, Erweiterungen und Einschränkungen gegenüber Global, Syntaxfehler, abweichende Einstellungen und MCP-Server
- **Risiko-Kennzeichnung:** weit gefasste Erlaubnisse wie `Bash` ohne Muster oder `Edit` auf jede Datei werden als hohes bzw. erhöhtes Risiko markiert
- **Bestätigen oder ablehnen:** Jeder Befund hat einen Haken „Einverstanden“ und einen Knopf „Ablehnen“. Entschiedene Befunde werden eingeklappt, bleiben aber sichtbar. Ändert sich der Unterschied später, ist der Befund automatisch wieder offen.
- **Sammel-Bestätigung:** derselbe Befund in vielen Projekten lässt sich auf einmal bestätigen oder ablehnen
- **Rechte-Übersicht:** alle Rechte und Einstellungen aus Global und allen Projekten nebeneinander – „wie eingetragen“ (je Datei) oder „wirksam“ (je Projekt), mit Filter „Nur Unterschiede“, farbiger Hervorhebung jeder Abweichung zu Global und Zusammenfassen identischer Projekte zu einer Spalte
- **Hooks-Übersicht:** alle Hooks aus Global und allen Projekten mit **Kurzbeschreibung in Klartext** (wann · wobei · was passiert), Risiko-Kennzeichen, Filtern, Suche und Seiten – plus **Kopieren oder Verschieben** in andere Projekte mit Vorschau, Bestätigung und „Rückgängig“
- **Hooks, Plugins & Skills:** was in welchem Projekt wirksam ist – Hooks, Plugins, Skills, Agents, Commands, MCP-Server und Namen von Umgebungsvariablen
- **Markdown-Vergleich:** zwei beliebige `.md`-Dateien zeilenweise gegenüberstellen, z. B. die globale `CLAUDE.md` mit der eines Projekts
- **Korrekturen** mit Vorher/Nachher-Vorschau, Sicherungskopie und „Rückgängig“
- **Projekte auf Netzlaufwerken und in der Cloud** (Sync-Client), abgesichert über eine ausdrückliche Server-Bestätigung
- **Bericht exportieren** als Markdown-Datei
- **Klickbare Pfade:** Dateien öffnen sich im Standardprogramm, Ordner im Explorer

Die Oberfläche ist auf **Deutsch**.

---

## Voraussetzungen

| | |
|---|---|
| **Python** | 3.10 oder neuer (entwickelt mit 3.13) |
| **Zusatzpakete** | keine – nur die Python-Standardbibliothek |
| **Browser** | ein aktueller Browser (Chrome, Edge, Firefox) |
| **Betriebssystem** | Windows, macOS und Linux. Entwickelt unter Windows 11; die automatischen Tests laufen bei jedem Upload auf allen drei Systemen mit Python 3.10 und 3.13. Netzwerkfreigaben (`\\server\…`) und Netzlaufwerke werden nur unter Windows als solche erkannt. |
| **Optional** | `tkinter` (bei Python für Windows dabei) für den Ordner-Auswahldialog; ohne `tkinter` lassen sich Pfade von Hand eintragen |

Prüfen, ob Python installiert ist:

```bash
python --version
```

Unter macOS und Linux heißt der Befehl oft `python3` – dann in allen Beispielen `python3` statt `python` verwenden.

---

## Start

Im Projektordner ein Terminal öffnen – unter Windows im Explorer: Rechtsklick auf eine freie Stelle → **„Im Terminal öffnen“**; unter macOS/Linux ein Terminal öffnen und mit `cd` in den Ordner wechseln – und eingeben:

```bash
python dashboard.py
```

Der Browser öffnet sich automatisch mit dem Dashboard. Das Terminal-Fenster muss geöffnet bleiben. Beenden geht auf zwei Wegen:

- **Dashboard-Tab schließen** – etwa 10 Sekunden danach beendet sich das Dashboard selbst und gibt den Port frei. Andere Browser-Tabs dürfen offen bleiben; gezählt werden nur Tabs, in denen das Dashboard geöffnet ist. Ist es in mehreren Tabs offen, läuft es bis zum letzten. Neuladen (F5) beendet es nicht. Stürzt der Browser ab, beendet es sich nach etwa 2½ Minuten ohne Lebenszeichen; Ruhezustand des Rechners zählt nicht. Die Tabs melden sich dafür nur beim eigenen Server auf `127.0.0.1` – keine Abrufe nach außen.
- **Strg+C** im Terminal-Fenster.

**Mit Beispieldaten ausprobieren** – verändert keine echten Dateien:

```bash
python dashboard.py --demo
```

**Weitere Optionen:**

| Befehl | Wirkung |
|---|---|
| `python dashboard.py --port 8766` | fester anderer Port (Standard: 8765). Ohne `--port` weicht das Dashboard bei belegtem Port selbst auf den nächsten freien aus (8766, 8767 …) und meldet das – etwa wenn ein älterer Start noch läuft |
| `python dashboard.py --no-browser` | Browser nicht automatisch öffnen |
| `python dashboard.py --keep-running` | weiterlaufen, auch wenn kein Dashboard-Tab mehr offen ist (nur Strg+C beendet) |
| `python dashboard.py scan` | nur scannen und das Ergebnis im Terminal ausgeben, ohne Oberfläche; speichert es zusätzlich als `scan.json` im [Datenordner](#eigene-daten-und-entfernen) (mit `--out <Datei>` an anderer Stelle) |

### Der Link mit Sitzungsschlüssel

Beim Start zeigt das Terminal eine Adresse wie `http://localhost:8765/#t=…`. Der Teil hinter `#t=` ist ein **Sitzungsschlüssel**, der bei jedem Start neu erzeugt wird. Ohne ihn liefert das Dashboard keine Daten.

- Der automatisch geöffnete Browser hat den Schlüssel bereits.
- Öffnest du das Dashboard später in einem anderen Fenster, nimm den Link aus dem Terminal.
- Erscheint „Zugang geschützt“, fehlt der Schlüssel oder er stammt von einem früheren Start.

> **Nach einem Update** des Dashboards im Terminal Strg+C drücken und neu starten. Läuft noch ein alter Stand, zeigt die Oberfläche oben einen roten Hinweis.

---

## Ersteinrichtung und Ablageorte

Beim ersten Start fragt das Dashboard nach zwei Orten:

1. **Projekt-Ordner** – ein oder mehrere Ordner, in denen deine Projekte liegen. Jeder direkte Unterordner zählt als Projekt. Vorgeschlagen werden übliche Ordner, die es auf deinem Rechner gibt, z. B. `~/Projekte`, `~/Projects`, `~/code` oder `~/source/repos`.
2. **Globaler Claude-Ordner** – normalerweise `~/.claude` (unter Windows `%USERPROFILE%\.claude`).

Ordner lassen sich über **„Durchsuchen …“** (Windows-Ordnerdialog) wählen oder als Pfad einfügen. Jeder Ordner wird sofort geprüft, z. B. „✓ 3 Projekte: …“.

**Später ändern:** Seitenleiste → **Ablageorte**, oder in der Übersicht auf **„ändern“** klicken.

### Netzlaufwerke und Cloud-Ordner

| Art | Beispiel |
|---|---|
| Netzwerkfreigabe | `\\fileserver\Projekte` |
| Verbundenes Netzlaufwerk | `Z:\Projekte` |
| Cloud mit Sync-Client | OneDrive / SharePoint, Google Drive, Dropbox |

- **Server müssen bestätigt werden.** Beim Zugriff auf `\\server` sendet Windows automatisch Anmeldeinformationen an diesen Server. Das Dashboard greift deshalb erst nach der Bestätigung „Ich kenne den Server … und vertraue ihm“ auf einen Server zu.
- **Keine Zugangsdaten:** Das Dashboard nutzt nur deine Windows-Anmeldung und speichert keine Passwörter.
- **Cloud-Dateien „nur online verfügbar“** werden nicht gelesen, damit nichts massenhaft heruntergeladen wird.
- **Nicht erreichbare Server** blockieren das Dashboard nicht; sie werden in der Übersicht gemeldet.
- Cloud-Dienste **direkt** (ohne Sync-Client) werden bewusst nicht unterstützt, weil dafür Zugangsdaten gespeichert werden müssten.

---

## Bedienung

### Startseite

Die **Abweichungs-Tabelle** zeigt Global als Bezug in der ersten Zeile und darunter jedes Projekt:

| Spalte | Bedeutung |
|---|---|
| **Status** | Ampel |
| **Modus** | wirksamer `defaultMode`; `acceptEdits` und `bypassPermissions` sind hervorgehoben |
| **Konflikte** | Widersprüche, wirkungslose Regeln, Syntaxfehler |
| **Risiko** | weit gefasste Erlaubnisse |
| **Mehr erlaubt / Eingeschränkt** | Regeln, die mehr erlauben bzw. mehr einschränken als Global |
| **Einstellungen** | abweichende Einstellungen wie Modus, Hooks, Modell |
| **Weitere** | MCP-Server und Überlappungen |
| **Offen / Bestätigt** | Summen |

Ein Klick auf einen Spaltenkopf sortiert (Standard: dringendste zuerst), ein Klick auf eine Zeile öffnet die Befunde des Projekts. „Nur Projekte mit offenen Abweichungen“ blendet unauffällige Projekte aus. Über den Umschalter „Tabelle | Kacheln“ gibt es alternativ eine Kachelansicht.

### Kopfzeile

- **Neu scannen** – alle Ordner erneut einlesen. Dasselbe passiert beim Neuladen der Browser-Seite (F5 oder Reload-Knopf), sodass Änderungen an Dateien außerhalb des Dashboards sofort sichtbar sind.
- **Auto-Scan** – alle 60 Sekunden automatisch neu scannen (pausiert, solange das Fenster verdeckt oder ein Dialog offen ist)
- **Bericht exportieren** – lädt eine Markdown-Datei mit Status, Befunden, Rechte-Tabellen und Änderungen herunter. Der Bericht enthält Ordnerpfade (und damit meist deinen Benutzernamen) sowie Projektnamen – vor dem Weitergeben prüfen.

### Detailansicht eines Projekts (oder von Global)

| Reiter | Inhalt |
|---|---|
| **Befunde** | alle Befunde mit Haken „Einverstanden“ und Knopf „Ablehnen“; filterbar nach Stufe (Fehler, Warnung, Hinweis) oder Status (abgelehnt, bestätigt) |
| **Einstellungen** | je Settings-Datei eine Karte mit allen Rechten und Werten; bei Projekten steht Global zum Vergleich daneben |
| **Rechte-Vergleich** | Tabelle Regel · Global · Projekt · Lokal · Wirksam · Befund; darunter alle Hooks, die im Projekt laufen (eigene und von Global geerbte) |
| **Dateien** | Settings-Dateien und alle `.md`-Dateien mit Vorschau |
| **Hooks & MCP** | Hooks (mit Kurzbeschreibung, Kopieren/Verschieben) und MCP-Server dieses Bereichs |

### Werkzeuge (Seitenleiste)

| Werkzeug | Inhalt |
|---|---|
| **Alle Befunde** | jeder Befund einmal, mit allen betroffenen Projekten; Bestätigen oder Ablehnen für alle auf einmal (mit Rückfrage) |
| **Rechte-Übersicht** | alle Rechte und Einstellungen aller Projekte nebeneinander; Ansicht „wie eingetragen“ oder „wirksam“; „Nur Unterschiede“; „Gleiche zusammenfassen“; Projekte einzeln ein- und ausblendbar |
| **Hooks** | alle Hooks aller Projekte mit Kurzbeschreibung; Filter nach Projekt, Ereignis, Ebene und Risiko, Suche, Seiten (10/25/50/100 pro Seite); Knopf „Kopieren / Verschieben …“ je Hook (siehe [Hooks kopieren und verschieben](#hooks-kopieren-und-verschieben)). Liegen Hooks in einer Settings-Datei, die Claude Code nicht liest (siehe „Falsche Ablage“ unter [Was erkannt wird](#was-erkannt-wird)), steht oben ein gelber Hinweis mit Link zum Projekt – diese Hooks selbst stehen bewusst nicht in der Liste, weil sie nie ausgeführt werden |
| **Hooks, Plugins & Skills** | Hooks, Plugins, Plugin-Quellen, Skills, Agents, Commands, MCP-Server und Umgebungsvariablen (nur Namen) über alle Projekte; Globales ist als „geerbt“ erkennbar, überdeckte globale Skills/Agents/Commands als „eigene Version“ |
| **Markdown-Vergleich** | zwei `.md`-Dateien zeilenweise vergleichen (A · B · Vergleich) |
| **Änderungen** | alle Korrekturen und kopierten/verschobenen Hooks mit Sicherungskopie und „Rückgängig“ |
| **Ablageorte** | Projekt-Ordner und globalen Claude-Ordner ändern |

### Bestätigen und Ablehnen

- **Einverstanden** (oben rechts in der Befund-Kachel): Der Unterschied ist gewollt. Die Kachel klappt zu und zählt nicht mehr als offen.
- **Ablehnen** (am Fuß der Kachel, bewusst mit Abstand): Der Unterschied ist nicht gewollt. Die Kachel klappt zu, ist rot markiert und bleibt **offen**, bis der Unterschied behoben ist.
- Ein Klick auf die Kopfzeile einer zugeklappten Kachel klappt sie wieder auf.
- Kommt ein offener Befund auch in anderen Projekten vor, bietet die Kachel „In allen N Projekten bestätigen …“ an.

---

## Was erkannt wird

Claude Code führt die Regeln aller Ebenen zusammen. Dabei gilt **`deny` vor `ask` vor `allow`** – unabhängig davon, in welcher Ebene eine Regel steht.

| Befund | Beispiel | Stufe |
|---|---|---|
| **Widerspruch** | Global `deny Edit(.env*)`, Projekt `allow Edit(.env*)` | Fehler (bei allow ↔ ask: Warnung) |
| **Wirkungslose Regel** | Projekt `allow Edit(secrets/config.json)`, aber Global `deny Edit(secrets/**)` | Warnung |
| **Überlappung** | Lokal `allow Edit(**)`, eingeschränkt durch globale `deny`-Regeln | Hinweis |
| **Erweiterung / Einschränkung** | `Edit(docs/**)` steht nur im Projekt, nicht in Global | Hinweis |
| **Syntax** | `"Edit src/**"` statt `"Edit(src/**)"`, Kommentare in der JSON-Datei | Fehler oder Warnung |
| **Abweichende Einstellung** | `defaultMode` im Projekt `acceptEdits`, Global `default` | Warnung (bei `bypassPermissions`: Fehler) |
| **MCP-Server** | Server nur im Projekt, oder anders konfiguriert als in Global | Hinweis bzw. Warnung |
| **Falsche Ablage** | Settings-Datei direkt im Projektordner (`<Projekt>/settings.json`), im Ordner `claude` ohne Punkt, in `.claude/.claude/` oder in `.claude` mit anderem Namen (`settings.js`, `settings_ALT.json` …) – Claude Code liest sie nicht, ihre Hooks und Rechte wirken also nicht. Enthält sie Hooks, weist zusätzlich die Seite **Hooks** darauf hin. Statt „Einverstanden/Ablehnen“ gibt es hier **Ist Absicht (z. B. Sicherungskopie)** und **Richtig ablegen …** (siehe [Korrekturen](#korrekturen)) | Warnung (enthält sie Hooks/Rechte bzw. fehlt die richtige Datei), sonst Hinweis – etwa bei einer Sicherungskopie |
| **Risiko** | `Bash`/`PowerShell` ohne Muster, Schreibrechte außerhalb des Projekts, Modus `bypassPermissions` (hohes Risiko); `Edit`/`Write` ohne Muster, `WebFetch` ohne Muster, heikle Befehle wie `rm`, `curl`, `git push`, `enableAllProjectMcpServers` (erhöhtes Risiko) | Warnung bzw. Hinweis |

Risiken werden nur gemeldet, wenn die Regel wirklich wirkt (nicht durch `deny`/`ask` überdeckt). Von Global geerbte Risiken stehen nur bei Global, nicht bei jedem Projekt.

Der Abgleich von Mustern (welche Regel welche überdeckt) ist eine **Annäherung** an das Verhalten von Claude Code, kein exakter Nachbau.

---

## Korrekturen

Für eindeutige Fälle schlägt das Dashboard eine Korrektur vor (Widersprüche, wirkungslose Regeln, falsche Schreibweise, Kommentare im JSON).

1. **„Korrektur ansehen …“** zeigt Vorher/Nachher der betroffenen Datei.
2. Erst **„Änderung übernehmen“** schreibt die Datei.
3. Vorher wird eine **Sicherungskopie** angelegt; unter **Änderungen** lässt sich jede Korrektur **rückgängig** machen.

Schutzmaßnahmen:

- Hat sich die Datei seit dem Scan verändert, bricht das Dashboard ab.
- Geschrieben wird genau das, was in der Vorschau gezeigt wurde.
- Aus einem Projekt heraus wird nie die globale Datei geändert; **Managed Settings** werden nie geändert.
- Dateien auf Netzlaufwerken oder in der Cloud brauchen eine zusätzliche Bestätigung, weil die Änderung auch andere betrifft.
- Erweiterungen, Risiken und abweichende Einstellungen sind bewusste Entscheidungen und werden nur bestätigt, nicht automatisch korrigiert.

> **Hinweis:** Beim Speichern wird die Datei neu formatiert. Kommentare (`//`) in der Settings-Datei gehen dabei verloren – das ist in der Vorschau sichtbar.

### Falsch abgelegte Settings-Datei richtig ablegen

Bei einem Befund „Falsche Ablage“ verschiebt **Richtig ablegen …** die Datei an die Stelle, die Claude Code liest (z. B. `settings.json` aus dem Projektordner nach `.claude/settings.json`):

1. Rückfrage „Soll die Datei in den korrekten Ordner verschoben werden?“ mit **Ja** oder **Nein** – davor steht, von wo nach wo.
2. Gibt es am Ziel **schon eine Datei** mit diesem Namen, wird sie vorher umbenannt (z. B. in `settings.vorher-2026-12-18-1617.json`). Das steht schon in der Rückfrage. Die umbenannte Datei wird danach nicht mehr gelesen – ihre Einträge wirken erst wieder, wenn du sie selbst übernimmst. Das Dashboard meldet sie anschließend als „Settings-Datei wird nicht gelesen“.
3. Danach zeigt das Dashboard, was passiert ist, mit Links zum Zielpfad und zur umbenannten Datei, damit du sie dir direkt ansehen kannst.

Es wird nur verschoben und umbenannt, nie Inhalt geändert oder gelöscht. **Rückgängig** legt beide Dateien wieder an ihren alten Platz bzw. unter ihren alten Namen – direkt im Fenster oder später unter „Änderungen“, solange die Dateien seitdem nicht verändert wurden.

### Hooks kopieren und verschieben

Über **„Kopieren / Verschieben …“** (Werkzeug „Hooks“ oder Reiter eines Projekts) lässt sich ein Hook in andere Projekte oder nach Global übernehmen:

1. **Kopieren** (Hook bleibt in der Quelle) oder **Verschieben** (Hook wird aus der Quelle entfernt) wählen – Standard ist Kopieren.
2. Zieldatei wählen: **Projekt** (`.claude/settings.json`, geteilt, meist im Git) oder **Lokal** (`.claude/settings.local.json`, nur dieser Rechner). Global hat nur `settings.json`.
3. Ziele ankreuzen. Ziele, in denen der Hook schon steht, sind gesperrt („bereits vorhanden“); fehlt die Zieldatei, wird sie angelegt.
4. **Vorschau** mit Vorher/Nachher je Datei und einem deutlichen Hinweis, ob kopiert oder verschoben wird. Wer sich vertan hat, wechselt dort mit einem Klick („Doch nur kopieren“ / „Stattdessen verschieben“), geht zurück oder bricht ab – geschrieben ist bis dahin nichts.
5. Erst **„Jetzt kopieren“ / „Jetzt verschieben“** schreibt. Danach bietet der Dialog sofort **„Rückgängig“** an; später geht das unter **Änderungen**.

Es gelten dieselben Schutzmaßnahmen wie bei den Korrekturen (Sicherungskopie, Abbruch bei zwischenzeitlich geänderten Dateien, nur Gezeigtes wird geschrieben, nie Managed Settings). Beim Verschieben werden zuerst die Ziele und zuletzt die Quelle geschrieben, sodass ein Hook bei einem Fehler höchstens doppelt vorhanden ist, aber nie verloren geht. Geheimnisse im Befehl (z. B. Tokens) bleiben maskiert, werden aber unverändert mitkopiert.

> **Kurzbeschreibung:** Sie wird anhand typischer Befehle erkannt (Ton abspielen, formatieren, Tests, Lint, Git, Webadressen, Löschen …) und ist eine Lesehilfe, keine Garantie. Maßgeblich ist der daneben angezeigte Befehl.

---

## Datenschutz und Sicherheit

- **Nur lokal.** Der Server lauscht ausschließlich auf `127.0.0.1` und ist aus dem Netzwerk nicht erreichbar. Es gibt keine Option, ihn freizugeben.
- **Kein Internet.** Das Dashboard baut keine Verbindungen ins Internet auf.
- **Hooks werden nie ausgeführt.** Das Dashboard liest Hook-Befehle nur, beschreibt sie und kann sie in andere Settings-Dateien kopieren oder verschieben. Ausgeführt werden Hooks ausschließlich von Claude Code selbst – auch ein Hook, der eine Webadresse aufruft, löst im Dashboard keinen Abruf aus.
- **Sitzungsschlüssel.** Ohne den Schlüssel aus dem Terminal liefert das Dashboard keine Daten – auch nicht an andere Programme, andere Windows-Benutzer oder KI-Agenten auf demselben Rechner. Fremde Webseiten können das Dashboard nicht ansprechen.
- **Geheimes bleibt verborgen** – in der Anzeige, im Vergleich und im Bericht:
  - Werte aus `env` und `headers` sowie Felder wie `*token*`, `*key*`, `*secret*`, `*password*`
  - Geheimnisse **innerhalb von Texten**, z. B. in Hook-Befehlen oder MCP-Adressen: `Bearer …`, `?api_key=…`, `--token …`, `https://nutzer:passwort@…` sowie bekannte Schlüsselformate (z. B. `sk-…`, `ghp_…`, `AKIA…`)
  - Die Erkennung arbeitet mit Mustern und kann ungewöhnliche Formate übersehen. **Inhalte von `.md`-Dateien und Rechte-Regeln werden nicht maskiert** – dort sollten keine Geheimnisse stehen.
- **Verknüpfungen** (Symlinks, Junctions) werden nie gelesen, betreten, geöffnet oder verändert – sie könnten auf private Dateien außerhalb des Projekts zeigen.
- **Öffnen** ist auf Ordner sowie `.md`- und `.json`-Dateien aus dem Scan beschränkt.
- **Eigene Daten außerhalb des Projektordners**, damit Git und KI-Agenten, die am Dashboard arbeiten, sie nicht sehen.
- **Inhalte aus Dateien werden nie als HTML ausgeführt**; Markdown wird sicher dargestellt.

**Schreibzugriffe** auf deine Settings-Dateien gibt es nur nach Vorschau und ausdrücklicher Zustimmung (siehe [Korrekturen](#korrekturen) und [Hooks kopieren und verschieben](#hooks-kopieren-und-verschieben)).

---

## Welche Dateien gelesen werden

**Rechte und Einstellungen**

| Ebene | Datei |
|---|---|
| Managed (falls vorhanden) | Windows: `C:\Program Files\ClaudeCode\managed-settings.json` · macOS: `/Library/Application Support/ClaudeCode/managed-settings.json` · Linux: `/etc/claude-code/managed-settings.json` |
| Global | `~/.claude/settings.json` |
| Projekt | `<Projekt>\.claude\settings.json` |
| Lokal | `<Projekt>\.claude\settings.local.json` |

**Markdown:** `CLAUDE.md`, `CLAUDE.local.md`, Regeln, Agents, Commands und Skills (global und je Projekt), Claudes Gedächtnis (`~/.claude/projects/*/memory/`) sowie alle übrigen `.md`-Dateien in den Projekten (bis 6 Ebenen tief, höchstens 2 MB je Datei).

**MCP-Server:** `<Projekt>/.mcp.json` und aus `~/.claude.json` **nur** die MCP-Einträge.

**Übersprungen** werden u. a. `node_modules`, `.venv`, `dist`, `build`, `.git` sowie `~/.claude/plugins` und `cache`.

---

## Eigene Daten und Entfernen

Das Dashboard speichert seine eigenen Daten (Ablageorte, Bestätigungen, Änderungsprotokoll, Sicherungskopien) außerhalb des Projektordners:

| System | Ordner |
|---|---|
| Windows | `%LOCALAPPDATA%\Dashboard für Claude\` |
| macOS | `~/Library/Application Support/Dashboard für Claude/` |
| Linux | `~/.local/share/dashboard-fuer-claude/` (bzw. `$XDG_DATA_HOME`) |

Der Ort lässt sich mit der Umgebungsvariable `DASHBOARD_DATA_DIR` ändern. Im Server-Betrieb (`python dashboard.py`) wird **keine** Sammeldatei mit allen gescannten Inhalten geschrieben; das Scan-Ergebnis bleibt nur im Arbeitsspeicher. Nur der Befehl `python dashboard.py scan` legt eine `scan.json` an.

Zusätzlich merkt sich der **Browser** für `localhost` Ansichtseinstellungen (gewählter Reiter, Filter) und den Sitzungsschlüssel des letzten Starts. Der Schlüssel ist nach dem Beenden des Dashboards wertlos.

**Vollständig entfernen:**

1. den Projektordner löschen,
2. den Datenordner (siehe Tabelle oben) löschen,
3. optional im Browser die Website-Daten für `localhost` löschen.

Weitere Spuren hinterlässt das Dashboard nicht.

---

## Grenzen

- Der Musterabgleich ist eine Annäherung an Claude Code; bei ungewöhnlichen Mustern kann er danebenliegen.
- Widersprüchliche **Anweisungen** in `.md`-Dateien werden nicht inhaltlich erkannt – der Markdown-Vergleich legt sie aber nebeneinander.
- Was ein installiertes Plugin selbst mitbringt (eigene Skills, Agents, Hooks), wird nicht erfasst.
- Korrekturen sowie kopierte/verschobene Hooks formatieren die Settings-Datei neu; Kommentare gehen dabei verloren.
- Die Kurzbeschreibung eines Hooks wird anhand typischer Befehle erkannt; bei eigenen Skripten nennt sie nur den Skriptnamen. Maßgeblich ist immer der angezeigte Befehl.
- Auf manchen Rechnern bleiben lokale Übertragungen über 64 KB gelegentlich hängen (Netzwerk-Stack des Rechners, z. B. Sicherheitssoftware). Das Dashboard komprimiert seine Antworten deshalb; bei sehr vielen Projekten kann es trotzdem vereinzelt zu Verzögerungen kommen.

---

## Für Entwickler

### Projektstruktur

```
dashboard.py      Startpunkt: Scan, Datenübernahme, lokaler Server
server.py         Webserver (nur 127.0.0.1), Schnittstelle /api/…
scanner/          Einlesen, Analyse, Korrekturen
  scan.py           Gesamtscan mit Zeitlimits je Ordner
  settings.py       Settings-Dateien lesen, Regeln zerlegen, Geheimes maskieren
  analysis.py       Befunde: Widersprüche, Überdeckungen, Abweichungen
  markdown.py       .md-Dateien sammeln
  mcp.py            MCP-Server aus .mcp.json und ~/.claude.json
  fixes.py          Korrekturen mit Vorschau, Sicherung, Rückgängig
  hooks.py          Hooks erfassen und in Klartext beschreiben
  hooktransfer.py   Hooks kopieren/verschieben (Vorschau, Prüfungen)
  misplaced.py      Settings-Dateien an falscher Stelle / mit falschem Namen
  relocate.py       „Richtig ablegen“: verschieben, vorhandene umbenennen, Rückgängig
  acks.py           Bestätigungen und Ablehnungen
  userconfig.py     Ablageorte, Server-Vertrauen
  locations.py      lokal / Netzwerk / Cloud, Zeitlimits, Verknüpfungen
ui/               Oberfläche (HTML, CSS, JavaScript – ohne Fremdbibliotheken)
beispieldaten/    Demo-Konfiguration für --demo (wird nie verändert)
tests/            automatische Tests
docs/screenshots/ Bilder für diese README (aus den Beispieldaten)
```

### Tests

```bash
python -m unittest discover -s tests -t .
```

Die Tests verwenden nur temporäre Ordner und eine Kopie der Beispieldaten; echte Konfigurationsdateien werden nicht berührt.

### Abhängigkeiten

Keine. Server, Scanner und Oberfläche nutzen ausschließlich die Python-Standardbibliothek bzw. reines JavaScript – es gibt keine Pakete, die aktualisiert oder geprüft werden müssen.

---

## Mitwirken

Beiträge sind willkommen – Fehlerberichte, Ideen und Pull Requests. Hinweise dazu stehen in [CONTRIBUTING.md](CONTRIBUTING.md). Sicherheitslücken bitte **nicht** öffentlich melden, sondern wie in [SECURITY.md](SECURITY.md) beschrieben.

---

## Lizenz

[MIT](LICENSE) – du darfst das Dashboard frei nutzen, verändern und weitergeben, auch in eigenen Projekten. Der Lizenzhinweis muss dabei erhalten bleiben.

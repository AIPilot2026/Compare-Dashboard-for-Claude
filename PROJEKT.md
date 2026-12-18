# Dashboard für Claude – Projektkonzept

> Stand: 05.11.2026 · Status: **Phasen 1–7 umgesetzt** · Start: `python dashboard.py` (Demo: `python dashboard.py --demo`)

## 1. Ziel

Ein lokales Dashboard, das **über alle Projekte hinweg** die Claude-Konfiguration sichtbar und vergleichbar macht:

- alle relevanten **`.md`-Dateien** (CLAUDE.md, Regeln, Agents, Commands, Skills)
- alle **Rechte (Settings / Permissions)**: global, projektweit, lokal und ggf. verwaltet (managed)

**Hauptzweck:** Konflikte zwischen globalen Rechten und Projekt-Rechten erkennen und vermeiden.
Unterschiede werden aufgezeigt. Ist der User mit einem Unterschied einverstanden, bestätigt er ihn per Haken – der Eintrag wird dann **minimiert**, bleibt aber weiterhin sichtbar.

---

## 2. Datenquellen

### 2.1 Settings-Dateien (Rechte)

| Ebene | Pfad (Windows) | Geltungsbereich |
|---|---|---|
| Managed (Unternehmen) | `C:\Program Files\ClaudeCode\managed-settings.json` | alle User/Projekte, nicht überschreibbar – *derzeit nicht vorhanden, wird nur angezeigt, falls sie auftaucht* |
| Global (User) | `%USERPROFILE%\.claude\settings.json` | alle Projekte des Users |
| Projekt (geteilt) | `<Projekt>\.claude\settings.json` | ein Projekt, meist im Git |
| Projekt (lokal) | `<Projekt>\.claude\settings.local.json` | ein Projekt, nur dieser Rechner |

**Rangfolge (höchste zuerst):** Managed → Kommandozeile → Projekt lokal → Projekt geteilt → Global.
Permission-Regeln aus allen Ebenen werden **zusammengeführt**; bei der Auswertung gilt **`deny` vor `ask` vor `allow`** – unabhängig davon, aus welcher Ebene die Regel stammt.

### 2.2 Markdown-Dateien

| Typ | Global | Projekt |
|---|---|---|
| Memory / Anweisungen | `~\.claude\CLAUDE.md` | `CLAUDE.md`, `.claude\CLAUDE.md`, `CLAUDE.local.md`, Unterordner-`CLAUDE.md` |
| Regeln | `~\.claude\rules\*.md` | `.claude\rules\*.md` |
| Subagents | `~\.claude\agents\*.md` | `.claude\agents\*.md` |
| Slash-Commands | `~\.claude\commands\*.md` | `.claude\commands\*.md` |
| Skills | `~\.claude\skills\*\SKILL.md` | `.claude\skills\*\SKILL.md` |
| Automatisches Gedächtnis | `~\.claude\projects\*\memory\**\*.md` | – |
| Sonstige `.md` (z. B. Konzepte, README) | – | **alle** übrigen `.md`-Dateien im Projekt (bis 6 Ebenen tief) |

Nicht erfasst: `~\.claude\plugins\`, `cache\` usw. (Fremdinhalte) sowie `.claude\worktrees\` (Kopien des Projekts).

### 2.3 Projekte finden

- **Ablageorte sind frei wählbar** (Ersteinrichtung beim ersten Start, später über „Ablageorte“ in der Seitenleiste oder „ändern“ in der Übersicht):
  - ein oder mehrere **Projekt-Ordner** (Vorschlag: `%USERPROFILE%\Projekte`)
  - der **globale Claude-Ordner** (Vorschlag: `%USERPROFILE%\.claude`)
  - Auswahl über den Windows-Ordnerdialog („Durchsuchen …“) oder Pfad einfügen; jeder Ordner wird sofort geprüft (Anzahl/Namen der Projekte)
  - gespeichert in `%LOCALAPPDATA%\Dashboard für Claude\konfiguration.json` (nur dieser Rechner); ungültige und verschachtelte Ordner werden abgelehnt
  - im Demo-Modus fest vorgegeben

### 2.5 Netzwerk- und Cloud-Ordner (Firmen)
| Art | Beispiel | Zugriff |
|---|---|---|
| Netzwerkfreigabe | `\\fileserver\Projekte` | Dateisystem mit der Windows-Anmeldung des Users |
| Netzlaufwerk | `Z:\Projekte` | wie oben (Ziel-Server wird erkannt) |
| Cloud mit Sync-Client | OneDrive/SharePoint, Google Drive, Dropbox | als lokaler Ordner |
| Cloud direkt (API) | – | **bewusst nicht unterstützt** – würde gespeicherte Zugangsdaten erfordern |

Schutzmaßnahmen:
- **Server-Vertrauen:** Ordner auf einem Server werden erst nach ausdrücklicher Bestätigung („Ich kenne den Server … und vertraue ihm“) überhaupt angefasst – Windows sendet beim Zugriff auf `\\server` automatisch Anmeldeinformationen (NTLM). Gespeichert in `trusted_servers`; eine manipulierte Konfigurationsdatei mit fremdem Server wird ignoriert.
- **Keine Zugangsdaten:** Das Dashboard speichert keine Passwörter/Tokens und spricht keine Cloud-Schnittstellen an.
- **Zeitlimits:** Ordner prüfen 8 s, Scan je Projekt-Ordner 120 s; nicht erreichbare Orte werden in der Übersicht gemeldet, der Rest wird trotzdem angezeigt.
- **Cloud-Platzhalter** („nur online verfügbar“) werden nicht gelesen (kein Massen-Download).
- **Größengrenze:** `.md`-Dateien über 2 MB werden nicht gelesen.
- **Geteilte Dateien:** Korrekturen an Dateien auf Netzlaufwerk/Cloud erfordern eine zusätzliche Bestätigung („betrifft auch andere“) – im Browser und serverseitig geprüft.
- **Jeder direkte Unterordner** von `Projekte\` gilt als Projekt
- Tiefer liegende Ordner (bis 3 Ebenen) gelten als Projekt, wenn sie `.claude\`, `CLAUDE.md` oder `.git\` enthalten
- Übersprungen werden u. a. `node_modules`, `.venv`, `dist`, `build`
- Aus `~\.claude.json` werden **nur MCP-Server** gelesen (global und je Projekt), nichts sonst

### 2.4 Hooks & MCP-Server
| Quelle | Ebene |
|---|---|
| `hooks` in den Settings-Dateien | je nach Datei (Global, Projekt, Lokal) |
| `~\.claude.json` → `mcpServers` | Global |
| `~\.claude.json` → `projects` → `<Pfad>` → `mcpServers` | Lokal |
| `<Projekt>\.mcp.json` → `mcpServers` | Projekt |

`env`, `headers` und geheime Argumente (z. B. `--api-key=…`) werden maskiert.

---

## 3. Funktionen

### 3.1 Übersicht
- Liste aller gefundenen Projekte mit Ampel: 🟢 keine Unterschiede · 🟡 nur bestätigte Unterschiede · 🔵 offene Hinweise · 🔴 offene Konflikte (Fehler/Warnungen)
- Anzahl `.md`-Dateien und Rechte je Projekt
- **Abweichungs-Tabelle** (Standardansicht, umschaltbar auf Kacheln): eine Zeile je Projekt mit Ampel, wirksamem Modus (`defaultMode`) und der Zahl offener Befunde je Art (Konflikte, Mehr erlaubt, Eingeschränkt, Einstellungen, Weitere, Offen, Bestätigt). Global steht als Bezug fest in der ersten Zeile. Sortierbar per Klick auf den Spaltenkopf (Standard: dringendste zuerst), Filter „Nur Projekte mit offenen Abweichungen“, Suchfeld ab 8 Projekten

### 3.1a Einstellungen & klickbare Pfade
- Reiter **„Einstellungen“** in jeder Detailansicht: je Settings-Datei eine Karte mit allen `allow`/`ask`/`deny`-Regeln (ungültige rot, mit richtiger Schreibweise) und allen weiteren Werten (`defaultMode`, `model`, `hooks`, `env` maskiert …). Bei Projekten wird Global zum Vergleich daneben gezeigt (abschaltbar).
- **Alle Pfade sind klickbar:** Dateien öffnen sich mit dem Standardprogramm, Ordner im Explorer. Der Server öffnet nur Pfade, die im Scan vorkommen (bzw. Sicherungen aus dem Änderungsprotokoll).

### 3.1b Hooks, Plugins & Skills
Werkzeug **„Hooks, Plugins & Skills“**: je Abschnitt eine Tabelle über Global und alle Projekte, die zeigt, was dort **wirksam** ist.
- Abschnitte: Hooks (Ereignis · Auslöser · Befehl), Plugins (`enabledPlugins`, an/aus), Plugin-Quellen (`extraKnownMarketplaces`), Skills, Agents, Commands, MCP-Server, Umgebungsvariablen (nur Namen)
- Globales gilt in jedem Projekt mit („von Global geerbt“, blass); Eigenes des Projekts kommt hinzu oder überschreibt (Lokal > Projekt > Global)
- Ein Skill/Agent/Command mit gleichem Namen wie ein globaler erscheint als „eigene Version – überdeckt die globale Version“
- „Nur Unterschiede“ (mit Hervorhebung und Zähler je Abschnitt) und „Gleiche zusammenfassen“ wie in der Rechte-Übersicht
- Nicht erfasst: Skills, Agents und Hooks, die ein installiertes Plugin selbst mitbringt

### 3.1c Hooks-Übersicht, Kopieren & Verschieben
Werkzeug **„Hooks“** (Seitenleiste) und Abschnitt „Hooks“ in den Reitern **Rechte-Vergleich** und **Hooks & MCP** jedes Projekts.
- Je Hook: Ebene, Ereignis, **Kurzbeschreibung** (wann · wobei · was passiert, z. B. „Wenn Claude mit einer Antwort fertig ist: Ton „tada.wav“ abspielen – mit Bedingung“), Risiko (hoch: Löschen, `git push`; erhöht: Webadressen, `git commit`), Hinweise („kann die Aktion blockieren“, „läuft im Hintergrund“), Befehl (maskiert), Zeitlimit, „gleich in N weiteren Dateien“
- Projekte zeigen ihre wirksamen Hooks: eigene + von Global geerbte (blass)
- Viele Hooks: Filter nach Projekt, Ereignis, Ebene, „Nur mit Risiko“, Suche, Zähler je Ereignis, **Seiten** (10/25/50/100 pro Seite, Auswahl wird gespeichert)
- **Kopieren / Verschieben** je Hook: Ziel Global oder Projekte (Datei „Projekt“ oder „Lokal“), Vorschau mit Diff je Datei, Umschalten Kopieren ↔ Verschieben in der Vorschau, „Rückgängig“ direkt im Ergebnis und unter „Änderungen“
- Technik: `scanner\hooks.py` (Erfassen, Beschreiben, Prüfsumme je Hook als HMAC mit Schlüssel je Programmlauf – verrät keine maskierten Geheimnisse), `scanner\hooktransfer.py` (Vorschau), `FixManager.apply_hook_transfer` (Schreiben mit Sicherung; neu angelegte Dateien und Ordner entfernt „Rückgängig“ wieder). API: `/api/hooks/preview`, `/api/hooks/apply` (API-Version 7)

### 3.2 Rechte-Vergleich (Kernfunktion)
Pro Projekt eine Tabelle: **Regel | Global | Projekt | Lokal | Effektiv | Status**

Beispiel (global wie im Screenshot, Projekt abweichend):

| Regel | Global | Projekt | Effektiv | Befund |
|---|---|---|---|---|
| `Bash(git *)` | ask | allow | **ask** | ⚠️ Projekt-`allow` wirkungslos, da `ask` vorgeht |
| `Edit(.env*)` | deny | allow | **deny** | 🔴 Widerspruch – `deny` gewinnt |
| `Edit(docs/**)` | – | allow | allow | ℹ️ nur im Projekt erweitert |
| `Edit(src/**)` | allow | – | allow | ✅ geerbt |

**Erkannte Konflikt-Arten:**
1. **Widerspruch** – gleiche Regel in verschiedenen Ebenen mit unterschiedlicher Wirkung (allow ↔ deny/ask)
2. **Wirkungslose Regel** – `allow` wird durch `deny`/`ask` einer anderen Ebene überdeckt
3. **Überlappung** – Muster überschneiden sich (z. B. global `deny Edit(secrets/**)`, Projekt `allow Edit(**)`)
4. **Erweiterung** – Projekt erlaubt mehr als global (Hinweis, kein Fehler)
5. **Syntaxfehler** – ungültige Regeln, z. B. `"Edit src/**"` statt korrekt `"Edit(src/**)"`, oder Kommentare (`//`) in JSON-Dateien
6. **Andere Settings** – abweichende Werte bei `defaultMode`, `model`, `env`, Hooks, MCP-Servern
7. **Falsche Ablage** – Settings-Dateien, die Claude Code nicht liest (`scanner\misplaced.py`): direkt im Projektordner, im Ordner `claude` ohne Punkt, in `.claude\.claude\`, oder in `.claude` mit anderem Namen. Außerhalb von `.claude` nur, wenn die Datei typische Claude-Schlüssel enthält (`permissions`, `hooks` …), damit Einstellungen anderer Programme nicht gemeldet werden. Warnung bei Hooks/Rechten bzw. fehlender richtiger Datei, sonst Hinweis (z. B. Sicherungskopie)
8. **Risiko** – weit gefasste Erlaubnisse der eigenen Ebene, sofern sie wirklich wirken (nicht durch `deny`/`ask` überdeckt):
   - **Hohes Risiko** (Warnung): `Bash`/`PowerShell` ohne Muster (jeder Befehl), Schreibrechte außerhalb des Projekts (`~/…`, `//…`, Laufwerkspfade), Modus `bypassPermissions`
   - **Erhöhtes Risiko** (Hinweis): `Edit`/`Write`/`NotebookEdit` ohne Muster (jede Datei), `WebFetch` ohne Muster, heikle Befehle wie `rm`, `curl`, `sudo`, `git push`, `Remove-Item`, sowie `enableAllProjectMcpServers`
   - Anzeige: eigene Spalte „Risiko“ in der Abweichungs-Tabelle, Kennzeichen an der Regel in „Einstellungen“ und in der Rechte-Übersicht, Befund unter „Befunde“ (bestätigbar wie alle anderen, keine automatische Korrektur)
   - Von Global geerbte Risiken stehen nur bei Global, nicht bei jedem Projekt

### 3.3 Bestätigen & Minimieren
- Jeder Unterschied hat eine Checkbox **„Einverstanden“** (oben rechts) und einen Knopf **„Ablehnen“** (am Fuß der Kachel – bewusst weit entfernt, damit man nicht versehentlich ablehnt)
- Bestätigt → Eintrag wird **eingeklappt/ausgegraut**, bleibt aber in der Liste (Filter „Bestätigte“)
- Abgelehnt → Eintrag wird **eingeklappt und rot markiert** („✗ Abgelehnt“, Filter „Abgelehnte“); er bleibt **offen** und zählt weiter in der Ampel, weil der Unterschied noch behoben werden sollte
- Eingeklappte Kacheln öffnen sich per **Klick auf die Kopfzeile**; „Ablehnung zurücknehmen“ macht die Ablehnung rückgängig, „Einverstanden“ wandelt sie in eine Bestätigung um
- Gespeichert wird: Projekt, Regel, beteiligte Werte, Hash des Unterschieds, Datum
- **Ändert sich der Unterschied** (Hash anders), wird die Bestätigung automatisch aufgehoben und der Eintrag wieder aufgeklappt
- **Sammel-Bestätigung:** Werkzeug „Alle Befunde“ zeigt jeden Befund einmal mit allen betroffenen Projekten (gleich = gleiche Art, Regel und beteiligte Einträge). Von dort oder aus einer Befund-Kachel („In allen N Projekten bestätigen …“) lässt sich ein Befund für alle Projekte bestätigen, ablehnen oder wieder öffnen – immer mit Rückfrage und Projektliste, bei Warnungen und Fehlern mit zusätzlichem Hinweis
- Bestätigungen liegen in einer eigenen Datei des Dashboards (z. B. `data\bestaetigungen.json`) – **die Claude-Settings werden nicht verändert**

### 3.4 Markdown-Vergleich
- Liste aller `.md`-Dateien je Projekt und global, mit Vorschau
- Diff-Ansicht zwischen zwei Dateien (z. B. globale vs. Projekt-`CLAUDE.md`)
- *Noch offen:* automatische Hinweise auf widersprüchliche Anweisungen (bräuchte inhaltliches Verständnis, z. B. mit Claude-Unterstützung) – bis dahin zeigt der Vergleich sie sichtbar nebeneinander

### 3.5 Korrekturen ausführen
Das Dashboard darf Settings-Dateien selbst anpassen – **aber nur nach Vorschau und Zustimmung**:

1. Dashboard schlägt eine Korrektur vor (z. B. widersprüchliche Regel im Projekt entfernen, Syntax `Edit src/**` → `Edit(src/**)`)
2. User sieht eine **Vorher/Nachher-Ansicht** (Diff) der betroffenen Datei mit Dateipfad
3. Erst nach Klick auf **„Änderung übernehmen“** wird geschrieben
4. Vor jedem Schreiben wird eine **Sicherungskopie** angelegt (`data\backups\<datum>_<id>_<ebene>_<datei>`)
5. Jede Änderung wird protokolliert (`data\aenderungen.json`) und kann unter „Änderungen“ rückgängig gemacht werden
6. Vor dem Schreiben wird geprüft, ob sich die Datei seit dem Scan verändert hat – falls ja, Abbruch und neuer Scan
7. Geschrieben wird nur, was in der Vorschau gezeigt wurde (Prüfsumme des Vorschlags wird mitgeschickt)
8. Rückgängig nur, wenn die Datei seit der Korrektur nicht erneut verändert wurde

**Automatisch korrigierbar:** Widerspruch (wirkungslose Einträge entfernen), wirkungslose Regel (entfernen), falsche Regel-Schreibweise (korrigieren), Kommentare im JSON (als gültiges JSON speichern).
Aus einem Projekt heraus werden nur Projekt-/Lokal-Dateien geändert, nie Global. Erweiterungen, Überlappungen und abweichende Einstellungen sind bewusste Entscheidungen und werden nur bestätigt, nicht korrigiert.
Hinweis: Beim Schreiben wird die Datei neu formatiert; vorhandene Kommentare gehen verloren (in der Vorschau sichtbar).

---

## 4. Grundsätze

- **Schreiben nur mit Zustimmung:** Claude-Konfigurationsdateien werden ausschließlich über 3.5 verändert, nie automatisch
- **Managed Settings werden nie verändert** (nur angezeigt)
- **Nur lokal:** Server lauscht ausschließlich auf `127.0.0.1`, keine Option zur Freigabe im Netzwerk, keine ausgehenden Internetverbindungen
- **Sitzungsschlüssel:** bei jedem Start neu (256 Bit), nur im Link aus dem Terminal (`#t=…`, wird nie an einen Server gesendet und sofort aus der Adresszeile entfernt); ohne Schlüssel liefert keine `/api`-Anfrage Daten – auch nicht für andere Programme, andere Windows-Benutzer oder KI-Agenten
- **Eigene Daten außerhalb des Projektordners** (`%LOCALAPPDATA%\Dashboard für Claude\`), damit KI-Agenten und Git sie nicht sehen; im Server-Betrieb keine Sammeldatei `scan.json` (Ergebnis nur im Arbeitsspeicher); der frühere Ordner `data\` wird beim Start übernommen
- **Verknüpfungen** (Symlinks/Junctions) und Dateien, die aufgelöst außerhalb des Ordners liegen, werden nie gelesen, betreten, geöffnet oder verändert
- **Öffnen** nur von Ordnern sowie `.md`/`.json`-Dateien aus dem Scan
- **Feste Dateiliste:** Der Server liefert nur die vier Oberflächen-Dateien aus (`index.html`, `app.js`, `markdown.js`, `style.css`) – kein Verzeichnis-Listing, keine anderen Dateien
- **Komprimierte Antworten (gzip):** Auf manchen Rechnern bleiben lokale Übertragungen über 64 KB gelegentlich ~20 s hängen (nachgewiesen auch ohne Dashboard-Code, Ursache im Netzwerk-Stack des Rechners). Komprimiert bleiben die Antworten deutlich darunter (z. B. 131 KB → 21 KB)
- **Lokal:** keine Daten verlassen den Rechner
- **Sensible Inhalte:** Werte aus `env` und Dateien wie `.env` werden maskiert angezeigt

---

## 5. Technik (entschieden: Python)

**Basis: Python 3.13, ohne Zusatzpakete (nur Standardbibliothek).**
Begründung: bereits installiert, keine Abhängigkeiten zu pflegen, gut geeignet für Dateien lesen und vergleichen.

| Baustein | Umsetzung |
|---|---|
| Scanner | Python-Skript, liest alle Quellen (`json`, `pathlib`) und erzeugt `data\scan.json` |
| Konflikt-Analyse | Python, eigener Glob-Abgleich (unterstützt `**`, Muster ohne `/` wie `.gitignore`) |
| Oberfläche | lokale Web-Oberfläche (HTML/JS), ausgeliefert über `http.server` |
| Speicherung Bestätigungen | `data\bestaetigungen.json`, geschrieben über den lokalen Server |
| Start | `python dashboard.py` → öffnet den Browser auf `http://localhost:8765` |

Ordnerstruktur:
```
Dashboard für Claude\
├─ PROJEKT.md
├─ dashboard.py    # Startpunkt: Scan + lokaler Server
├─ server.py       # lokaler Webserver (nur localhost)
├─ scanner\        # scan, settings, markdown, discovery, analysis, mcp, acks, fixes
├─ beispieldaten\  # Demo-Konfiguration für --demo (wird nie verändert)
├─ tests\          # python -m unittest discover -s tests -t .
├─ ui\             # index.html, app.js, markdown.js, style.css
└─ data\           # scan.json, bestaetigungen.json, aenderungen.json, backups\
                   # data\demo\ = Spielwiese des Demo-Modus (bei jedem Start neu)
```

---

## 6. Umsetzungsphasen

1. ✅ **Scanner** – Projekte finden, Settings & `.md`-Dateien einlesen, JSON ausgeben *(fertig 05.11.2026 – `python dashboard.py scan`, Tests: `python -m unittest discover -s tests -t .`)*
   - Erkennt bereits: ungültiges JSON (z. B. Kommentare), falsche Regel-Schreibweise inkl. Korrekturvorschlag
   - Maskiert `env`-Werte und Schlüssel wie `*token*`, `*key*`, `*secret*`
2. ✅ **Konflikt-Analyse** – effektive Rechte berechnen, Konflikt-Arten 1–6 erkennen *(fertig 05.11.2026 – `scanner\analysis.py`, Ergebnis in `scan.json` unter `analysis`)*
   - Stufen: **Fehler** (allow ↔ deny, ungültiges JSON, `bypassPermissions`), **Warnung** (allow ↔ ask, wirkungslose Regel, ungültige Regel, wichtige Settings wie `defaultMode`), **Hinweis** (Erweiterung, Einschränkung, Überlappung, sonstige Settings)
   - Jeder Befund hat einen **Fingerabdruck** (`fingerprint`) – Grundlage für die Bestätigungen in Phase 4
   - Musterabgleich ist eine Annäherung an Claude Code: Muster ohne `/` gelten in jedem Ordner (wie `.gitignore`), Edit-Regeln gelten für alle Schreib-Werkzeuge, Read-Regeln für alle Lese-Werkzeuge
3. ✅ **Dashboard-UI** – Übersicht, Vergleichstabelle, Ampel *(fertig 05.11.2026)*
   - Start: `python dashboard.py` (echte Daten, Port 8765) · `python dashboard.py --demo` (Beispieldaten aus `beispieldaten\`)
   - Reiter je Projekt: **Befunde** (filterbar nach Stufe), **Rechte-Vergleich** (Global | Projekt | Lokal | Wirksam | Befund, Filter „Nur Abweichungen“), **Dateien** (Settings und Markdown)
   - Server nur auf `127.0.0.1`, lehnt fremde Hosts/Herkunft ab; helles und dunkles Design
4. ✅ **Bestätigen & Minimieren** *(fertig 05.11.2026)*
   - Haken „Einverstanden“ und Knopf „Ablehnen“ je Befund; entschiedene werden eingeklappt, Reihenfolge: offen → abgelehnt → bestätigt
   - Klick auf die Kopfzeile klappt auf/zu; Filter „Abgelehnte“ und „Bestätigte“, Schaltfläche „Alle offenen Hinweise bestätigen“
   - Gespeichert in `data\bestaetigungen.json` mit Fingerabdruck, Projekt, Regel, Datum – ändert sich der Unterschied, ist der Befund wieder offen
5. ✅ **Markdown-Ansicht** *(fertig 05.11.2026)*
   - Reiter „Dateien“: Vorschau (formatiert oder Quelltext) je `.md`-Datei
   - Werkzeug „Markdown-Vergleich“: zwei beliebige `.md`-Dateien aus allen Projekten zeilenweise vergleichen; fehlt eine globale `.md`, steht ein Hinweis in der Auswahl
   - Werkzeug **„Rechte-Übersicht“**: Matrix aller Rechte (Zeilen) über Global und alle Projekte (Spalten), darunter alle weiteren Einstellungen
     - Ansicht „Wie eingetragen“: eine Spalte je Settings-Datei, ungültige Regeln mit ⚠
     - Ansicht „Wirksam“: eine Spalte je Projekt mit den tatsächlich geltenden Rechten (geerbte blass, „durch …“ bei Überdeckung) und den wirksamen Einstellungen (Lokal > Projekt > Global)
     - Auswahl „Gegenüberstellen“: Global und **alle Projekte** aus dem Projekt-Ordner, einzeln oder mehrere (Schaltflächen „Alle“/„Keine“); die Auswahl bleibt gespeichert
     - Projekte ohne eigene Settings-Datei erhalten eine Platzhalter-Spalte („keine eigene Settings-Datei“), in „Wirksam“ sieht man ihr Erbe von Global
     - Filter „Nur Unterschiede“, Suche; Klick auf Projektnamen öffnet dessen Einstellungen, Klick auf Pfad die Datei
     - **„Gleiche zusammenfassen“** (Standard: an): Projekte, deren Spalte in allen Zeilen der Tabelle denselben Inhalt hat, erscheinen als eine Spalte („5 identisch: Test 1, Test 2 …“). Global bleibt als Bezug immer für sich; Rechte und weitere Einstellungen werden getrennt gruppiert
6. ✅ **Korrekturen** *(fertig 05.11.2026)* – siehe 3.5; Werkzeug „Änderungen“ zeigt das Protokoll mit „Rückgängig“
7. ✅ **Erweiterungen** *(fertig 05.11.2026)*
   - Reiter „Hooks & MCP“; MCP-Befunde: zusätzlicher Server (Hinweis), abweichend konfigurierter Server (Warnung)
   - „Bericht exportieren“ → Markdown-Datei mit Status, Befunden (bestätigt ja/nein), Rechte-Tabellen und Änderungen
   - „Auto-Scan“ → alle 60 Sekunden neu scannen (pausiert, wenn das Fenster verdeckt oder ein Dialog offen ist)

**Tests:** 148 automatische Tests (davon 15 für Hooks, 8 für falsch abgelegte Settings-Dateien, 7 für „Richtig ablegen“, 10 für das Beenden beim Schließen des Tabs) (Scanner, Analyse, Server, Bestätigungen, Korrekturen inkl. Sicherheitsprüfungen, MCP).

### Mögliche nächste Schritte
- Widersprüchliche Anweisungen in `.md`-Dateien inhaltlich erkennen (z. B. mit Claude)
- Korrekturen, die Kommentare in JSON-Dateien erhalten

---

## 7. Offene Fragen

- [x] Node.js oder Python als Basis? → **Python** (05.11.2026)
- [x] Welche Ordner sollen gescannt werden? → `%USERPROFILE%\Projekte\` + global `%USERPROFILE%\.claude\`
- [x] Managed Settings berücksichtigen? → derzeit keine vorhanden; werden nur angezeigt, falls vorhanden
- [x] Darf das Dashboard Korrekturen anwenden? → **ja, nach Vorschau und Zustimmung** (siehe 3.5)

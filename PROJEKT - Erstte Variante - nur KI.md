# Dashboard für Claude – Projektkonzept

> Stand: 05.11.2026 · Status: Konzept / Entwurf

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
| Managed (Unternehmen) | `C:\Program Files\ClaudeCode\managed-settings.json` | alle User/Projekte, nicht überschreibbar |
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

### 2.3 Projekte finden

- Konfigurierbare Wurzelordner, z. B. `%USERPROFILE%\Projekte\`
- Ein Ordner gilt als Projekt, wenn er `.claude\`, `CLAUDE.md` oder `.git\` enthält
- Optional: zusätzlich bekannte Projekte aus `~\.claude.json` einlesen

---

## 3. Funktionen

### 3.1 Übersicht
- Liste aller gefundenen Projekte mit Ampel: 🟢 keine Unterschiede · 🟡 nur bestätigte Unterschiede · 🔴 offene Konflikte
- Anzahl `.md`-Dateien und Rechte je Projekt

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

### 3.3 Bestätigen & Minimieren
- Jeder Unterschied hat eine Checkbox **„Einverstanden“**
- Bestätigt → Eintrag wird **eingeklappt/ausgegraut**, bleibt aber in der Liste (Filter „bestätigte anzeigen“)
- Gespeichert wird: Projekt, Regel, beteiligte Werte, Hash des Unterschieds, Datum
- **Ändert sich der Unterschied** (Hash anders), wird die Bestätigung automatisch aufgehoben und der Eintrag wieder aufgeklappt
- Bestätigungen liegen in einer eigenen Datei des Dashboards (z. B. `data\bestaetigungen.json`) – **die Claude-Settings werden nicht verändert**

### 3.4 Markdown-Vergleich
- Liste aller `.md`-Dateien je Projekt und global, mit Vorschau
- Diff-Ansicht zwischen zwei Dateien (z. B. globale vs. Projekt-`CLAUDE.md`)
- Hinweise auf widersprüchliche Anweisungen (Phase 2, ggf. mit Claude-Unterstützung)

---

## 4. Grundsätze

- **Nur lesen:** Das Dashboard schreibt nie in Claude-Konfigurationsdateien (optional später: Änderungsvorschläge zum Kopieren)
- **Lokal:** keine Daten verlassen den Rechner
- **Sensible Inhalte:** Werte aus `env` und Dateien wie `.env` werden maskiert angezeigt

---

## 5. Technischer Vorschlag

| Baustein | Vorschlag |
|---|---|
| Scanner | Node.js- oder Python-Skript, liest alle Quellen und erzeugt `data\scan.json` |
| Oberfläche | lokale Web-Oberfläche (HTML/JS), im Browser geöffnet |
| Speicherung Bestätigungen | `data\bestaetigungen.json` |
| Musterabgleich Pfade | Glob-Bibliothek (z. B. `minimatch` / `pathspec`) für Überlappungen |

Geplante Ordnerstruktur:
```
Dashboard für Claude\
├─ PROJEKT.md
├─ scanner\        # Einlesen & Konflikt-Analyse
├─ ui\             # Dashboard-Oberfläche
└─ data\           # scan.json, bestaetigungen.json
```

---

## 6. Umsetzungsphasen

1. **Scanner** – Projekte finden, Settings & `.md`-Dateien einlesen, JSON ausgeben
2. **Konflikt-Analyse** – effektive Rechte berechnen, Konflikt-Arten 1–5 erkennen
3. **Dashboard-UI** – Übersicht, Vergleichstabelle, Ampel
4. **Bestätigen & Minimieren** – Checkboxen, Speicherung, Hash-Prüfung
5. **Markdown-Ansicht** – Liste, Vorschau, Diff
6. **Erweiterungen** – Hooks/MCP-Vergleich, Export als Bericht, automatischer Scan

---

## 7. Offene Fragen

- [ ] Node.js oder Python als Basis?
- [ ] Welche Wurzelordner sollen gescannt werden – nur `%USERPROFILE%\Projekte\` oder weitere?
- [ ] Sollen auch Managed Settings berücksichtigt werden (falls vorhanden)?
- [ ] Soll das Dashboard später Korrekturvorschläge direkt anwenden dürfen?

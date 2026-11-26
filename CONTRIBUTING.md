# Mitwirken

Danke, dass du das Dashboard weiterentwickeln möchtest! Beiträge jeder Größe sind willkommen: Fehlerberichte, Ideen, Verbesserungen an Texten oder Code.

## Fehler melden und Ideen vorschlagen

Bitte ein **Issue** anlegen mit:

- was du erwartet hast und was stattdessen passiert ist,
- Betriebssystem und Python-Version (`python --version`),
- falls möglich: Schritte zum Nachstellen, am besten mit `python dashboard.py --demo`.

**Keine echten Settings-Dateien, Pfade oder Geheimnisse in Issues einfügen.** Die Beispieldaten in `beispieldaten/` reichen meist zum Nachstellen.

Sicherheitslücken bitte nicht als Issue, sondern wie in [SECURITY.md](SECURITY.md) beschrieben melden.

## Code beitragen

1. Repository forken und einen eigenen Branch anlegen.
2. Änderung umsetzen.
3. Tests ausführen – alle müssen durchlaufen:

   ```bash
   python -m unittest discover -s tests -t .
   ```

4. Für neue Funktionen oder behobene Fehler einen Test ergänzen.
5. Die Oberfläche mit `python dashboard.py --demo` im Browser prüfen.
6. Pull Request öffnen und kurz beschreiben, was sich ändert und warum.

## Grundsätze des Projekts

Bitte bei Änderungen beachten – sie sind der Kern des Sicherheitskonzepts:

- **Keine Fremdpakete.** Nur Python-Standardbibliothek und reines JavaScript, damit es keine Abhängigkeiten zu prüfen gibt.
- **Nur lokal.** Der Server lauscht ausschließlich auf `127.0.0.1`; keine Verbindungen ins Internet.
- **Sitzungsschlüssel** für jede `/api`-Anfrage beibehalten.
- **Nie ohne Zustimmung schreiben.** Änderungen an Settings-Dateien nur über Vorschau, Bestätigung und Sicherungskopie.
- **Geheimes maskieren** (`env`, Tokens, Schlüssel) – nichts davon in Anzeige, Bericht oder Protokoll.
- **Inhalte aus Dateien nie als HTML ausführen**; die Oberfläche baut alles über `textContent`.
- **Verknüpfungen** (Symlinks/Junctions) nicht lesen, betreten oder verändern.
- Ändert sich die Schnittstelle zwischen Oberfläche und Server, `API_VERSION` in `server.py` **und** `REQUIRED_API_VERSION` in `ui/app.js` erhöhen.

## Sprache

Die Oberfläche und die Texte im Code sind auf Deutsch. Übersetzungen oder eine zweite Sprache sind als Beitrag willkommen.

## Lizenz

Mit einem Beitrag erklärst du dich einverstanden, dass er unter der [MIT-Lizenz](LICENSE) des Projekts veröffentlicht wird.

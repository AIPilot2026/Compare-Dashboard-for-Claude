# Sicherheit

Das Dashboard liest Claude-Code-Konfigurationen und kann – nach ausdrücklicher Zustimmung – Settings-Dateien ändern. Sicherheit hat deshalb Vorrang.

## Sicherheitslücke melden

Bitte **nicht** als öffentliches Issue melden. Nutze stattdessen die private Meldung von GitHub:

**Repository → Reiter „Security“ → „Report a vulnerability“**

Hilfreich sind:

- eine Beschreibung der Lücke und ihrer Auswirkung,
- Schritte zum Nachstellen (am besten mit `python dashboard.py --demo`),
- Betriebssystem und Python-Version.

Bitte keine echten Zugangsdaten, Settings-Dateien oder persönlichen Pfade mitschicken.

## Sicherheitskonzept in Kürze

- Server nur auf `127.0.0.1`, keine Freigabe ins Netzwerk, keine Verbindungen ins Internet
- Sitzungsschlüssel (bei jedem Start neu) für jede Datenabfrage; zusätzlich Prüfung von Host und Herkunft
- Schreiben nur nach Vorschau und Bestätigung, mit Sicherungskopie und Prüfsumme; Managed Settings werden nie verändert
- Server-Ordner (`\\server\…`) erst nach ausdrücklicher Vertrauensbestätigung, keine gespeicherten Zugangsdaten
- Verknüpfungen werden nicht gelesen, geöffnet oder verändert
- Geheime Werte werden maskiert
- Keine Fremdpakete

Ausführlich: Abschnitt „Datenschutz und Sicherheit“ in der [README](README.md).

# ADHD Hub in einer separaten NUC-VM testen

Die Anleitung setzt eine **frische Linux-VM** mit Docker Engine, Compose v2, OpenSSL und SSH voraus. Der Docker-Kontext muss auf die Test-VM zeigen. Der Produktions-Hub bleibt unverändert. Kein bisheriges Volume einbinden und keine produktive .env übernehmen.

## 1. Teststand beziehen

Bei einem Quellarchiv den Inhalt entpacken und in das Verzeichnis mit `compose.nuc-test.yaml` wechseln. Alternativ aus dem Git-Bundle den Branch in einem neuen Klon herstellen. Dazu das Bundle neben dem neuen Klon ablegen.

```sh
git clone https://github.com/pol4rfuchs/adhd-hub.git hub-test
cd hub-test
git bundle verify ../cognitive-support.bundle
git fetch ../cognitive-support.bundle refs/heads/feature/cognitive-support:refs/heads/feature/cognitive-support
git switch feature/cognitive-support
```

## 2. Leere Testinstanz starten

```sh
docker context show
umask 077
test -f ../nuc-test.env || printf 'NUC_TEST_TOKEN=%s\n' "$(openssl rand -hex 32)" > ../nuc-test.env
docker compose --env-file ../nuc-test.env -f compose.nuc-test.yaml up --build -d
docker compose --env-file ../nuc-test.env -f compose.nuc-test.yaml ps
curl --retry 20 --retry-delay 3 --retry-all-errors -fsS http://127.0.0.1:18788/api/health
```

Das Projekt `adhd-hub-nuc-test` erhält ein eigenes Volume. Der Hub hängt ausschließlich im internen Docker-Netz. Nginx ist nur über den Loopback-Port der VM erreichbar. Der Build benötigt Internet. Externe Dienste wie Forge, OpenClaw und externe KI bleiben für den Hub zur Laufzeit unerreichbar. Das ermöglicht einen Test mit kopierten Daten, ohne produktive Synchronisationen anzustoßen. Für den eigentlichen Import empfiehlt sich ein VM-Snapshot.

Auf dem eigenen Rechner einen SSH-Tunnel öffnen und offen lassen. Benutzer und IP ersetzen.

```sh
ssh -N -L 18788:127.0.0.1:18788 benutzer@VM-IP
```

Im Browser http://127.0.0.1:18788/ui/ öffnen. Als Token den Wert hinter dem Gleichheitszeichen aus `../nuc-test.env` der Test-VM verwenden. Keine Zugangsdaten in den Chat kopieren.

## 3. Bestehende Daten übernehmen

1. Am alten Hub die Version, Projektzahl, offene und erledigte Aufgaben sowie ein Beispiel mit Notizen und Erinnerung festhalten. Unter Settings ein verschlüsseltes Backup exportieren. Das Original sicher aufbewahren.
2. In einem getrennten Browserprofil prüfen, dass die **leere Testinstanz auf Port 18788** geöffnet ist. Unter Settings die Kopie importieren. Der Import ersetzt Daten auf der Zielinstanz. Der API-Import akzeptiert höchstens 80 MiB. Bei größerem Archiv oder unbekannter Version zuerst das Format prüfen.
3. Erneut anmelden. Ein Restore beendet bestehende Sitzungen. Bei geändertem Server-Token können verschlüsselte Zugangsdaten der Integrationen unlesbar sein. Diese im Test deaktiviert lassen.
4. Projektzahlen und Beispiel prüfen. Über My work einen alten Thread öffnen, Resume, Notizen und nächste Schritte vergleichen. Neue Testaufgaben mit einem klaren Präfix anlegen.
5. Über Now → Plan a small step Energie, Zeit und Übergabe speichern. Filter prüfen, fünf Minuten Fokus starten, eine abweichende Aktivität vergleichen. Über Strg+K einen Gedanken sichern, unter Progress → Done today einen ungeplanten Erfolg erfassen. Bei ausgeschalteter KI die lokale Aufgabenteilung testen.
6. Beide Dienste neu starten und erneut prüfen, ob alte und neue Daten vorhanden sind.

```sh
docker compose --env-file ../nuc-test.env -f compose.nuc-test.yaml restart
```

Zum Beenden die Container stoppen. Das Testvolume bleibt erhalten.

```sh
docker compose --env-file ../nuc-test.env -f compose.nuc-test.yaml down
```

Den Teststand nicht zurück in die Produktion importieren. Änderungen, die nach dem Export im alten Hub stattfinden, fehlen in der Kopie.

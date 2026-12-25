# Klopfer-Bot Docker Deployment

Diese Anleitung beschreibt, wie du den Klopfer-Bot mit Docker deployen kannst.

## Voraussetzungen

- Docker und Docker Compose installiert
- Discord Bot Token

## Setup

1. **Umgebungsvariablen konfigurieren**

   Kopiere die `.env.example` Datei zu `.env`:
   ```bash
   cp .env.example .env
   ```

   Öffne die `.env` Datei und füge deinen Discord Bot Token ein:
   ```
   TOKEN=dein_discord_bot_token_hier
   ```

2. **Konfiguration anpassen (optional)**

   - `config.json`: Passe den Bot-Prefix und den Invite-Link an

## Deployment

### Mit Docker Compose starten

```bash
docker-compose up -d
```

### Logs ansehen

```bash
docker-compose logs -f bot
```

### Services stoppen

```bash
docker-compose down
```

### Services neu starten

```bash
docker-compose restart
```

## Architektur

Der Bot spielt Musik (YouTube, SoundCloud, Bandcamp, ...) ohne einen externen
Lavalink-Server. Tracks werden über `yt-dlp` aufgelöst und per FFmpeg direkt in
den Voice-Channel gestreamt - es wird zu keinem Zeitpunkt etwas heruntergeladen
oder auf die Festplatte geschrieben. Das spart Speicherplatz und Zeit und
entfällt die Abhängigkeit von einem separaten, ausfallanfälligen Lavalink-Dienst.

Suchanfragen werden zuerst auf YouTube und bei Fehlschlag automatisch auf
SoundCloud aufgelöst. `yt-dlp` läuft als Subprozess in der Version, die in
`requirements.txt` festgelegt ist, und wird nur durch einen neuen Build aktualisiert -
es sind keine Cookies oder API-Tokens nötig.

Gegen YouTubes Bot-Erkennung ("Sign in to confirm you're not a bot", typisch bei
Server-/Datacenter-IPs) läuft der Sidecar-Service `pot-provider`
([bgutil-ytdlp-pot-provider](https://github.com/Brainicism/bgutil-ytdlp-pot-provider)),
der die von YouTube verlangten "PO Tokens" automatisch generiert - ohne Account
und ohne Cookies. Der Bot findet ihn über die Umgebungsvariable
`POT_PROVIDER_URL` (gesetzt in `docker-compose.yml`). Fällt der Service aus oder
ist die Variable nicht gesetzt (z.B. lokale Entwicklung), läuft die Musik ganz
normal weiter; YouTube kann dann lediglich wieder einzelne Anfragen ablehnen,
wofür der SoundCloud-Fallback greift.

## Volumes

- `bot-database`: Bot-Datenbank mit allen Daten und Einstellungen (persistent)
- `bot-leaderboard`: Altes `leaderboard.json`, wird nur noch einmalig importiert

## Update von einer Version mit JSON-Dateien

Beim ersten Start werden die alten JSON-Dateien automatisch in die Datenbank
importiert (die Logs zeigen `Imported ... into the database`). Die Dateien selbst
bleiben unverändert als Backup liegen. Die vorhandenen Volumes werden weiterverwendet.

`self_roles.json` und `youtube_subscriptions.json` lagen bisher **nicht** in einem
Volume und gehen beim Neuerstellen des Containers verloren. Falls sie existieren,
kopiere sie vor dem Update aus dem laufenden Container ins Projektverzeichnis,
damit sie beim Build mit ins Image kommen:

```bash
docker-compose cp bot:/app/self_roles.json .
docker-compose cp bot:/app/youtube_subscriptions.json .
docker-compose up -d --build
```

## Troubleshooting

### Musik-Befehle funktionieren nicht

1. Stelle sicher, dass der Bot die nötigen Berechtigungen auf Discord hat:
   - Voice Channel beitreten
   - In Voice Channels sprechen
   - Nachrichten senden

2. Überprüfe die Bot-Logs auf Fehler:
   ```bash
   docker-compose logs bot
   ```

3. Manche Plattformen (z.B. YouTube) ändern gelegentlich ihre interne API, worauf
   `yt-dlp` reagieren muss. Laden Songs nicht mehr, erhöhe die Version von `yt-dlp` in
   `requirements.txt` und baue den Bot neu (`docker-compose up -d --build`).

4. Meldet YouTube "Sign in to confirm you're not a bot", prüfe, ob der
   `pot-provider`-Service läuft (`docker-compose ps`, `docker-compose logs
   pot-provider`). Seine Version in `docker-compose.yml` muss zu
   `bgutil-ytdlp-pot-provider` in `requirements.txt` passen, aktualisiere immer beide.

## Entwicklung

Für lokale Entwicklung ohne Docker:

1. Installiere die Dependencies (inklusive FFmpeg, das systemweit installiert sein muss):
   ```bash
   pip install -r requirements.txt
   ```

2. Führe den Bot lokal aus:
   ```bash
   python bot.py
   ```

## Produktions-Hinweise

- Verwende ein `.env` File für sensible Daten (nicht in Git committen!)
- Überwache die Logs regelmäßig
- Erstelle regelmäßige Backups der Datenbank

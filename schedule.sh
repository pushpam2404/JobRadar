#!/bin/sh
# Crawl every 3 hours with launchd. Run again after changing the code or settings.
set -e
label=local.job-radar
app="$HOME/Library/Application Support/job-radar"
plist="$HOME/Library/LaunchAgents/$label.plist"
log="$HOME/Library/Logs/job-radar.log"

# launchd jobs can't read ~/Documents, so they run from a copy.
cd "$(dirname "$0")"
mkdir -p "$app"
rsync -a --delete --exclude __pycache__ \
    radar companies.yaml filters.yaml words.yaml pyproject.toml uv.lock scheduled-crawl.sh .env "$app/"
uv sync --quiet --no-dev --project "$app"

times=
for hour in 0 3 6 9 12 15 18 21; do
    times="$times<dict><key>Hour</key><integer>$hour</integer><key>Minute</key><integer>0</integer></dict>"
done

# AbandonProcessGroup keeps Colima alive after the crawl that started it ends.
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$label</string>
<key>ProgramArguments</key><array><string>/bin/sh</string><string>$app/scheduled-crawl.sh</string></array>
<key>StartCalendarInterval</key><array>$times</array>
<key>AbandonProcessGroup</key><true/>
<key>StandardOutPath</key><string>$log</string>
<key>StandardErrorPath</key><string>$log</string>
</dict></plist>
PLIST

launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "Scheduled. Next runs are at 00:00, 03:00, 06:00 and so on."

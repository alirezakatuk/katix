#!/bin/sh
# Watchdog (cron/systemd timer every minute): if Katix is unhealthy for 3 consecutive checks, switch to the last known good tag in /srv/katix-secrets/manager/last_good_tag.
S=/srv/katix-secrets/manager; [ -d "$S" ] || exit 0
H=$(docker inspect -f '{{.State.Health.Status}}' katix-app-1 2>/dev/null || echo missing)
if [ "$H" = healthy ]; then
  docker inspect -f '{{.Config.Image}}' katix-app-1 | sed 's/.*://' > $S/last_good_tag; echo 0 > $S/bad_count; exit 0
fi
N=$(( $(cat $S/bad_count 2>/dev/null || echo 0) + 1 )); echo $N > $S/bad_count
if [ "$N" -ge 3 ] && [ -s $S/last_good_tag ]; then
  cd /opt/katix && KATIX_TAG=$(cat $S/last_good_tag) docker compose -p katix up -d --no-build katix-app && echo 0 > $S/bad_count
  logger -t katix-watchdog "restored katix-app:$(cat $S/last_good_tag)"
fi

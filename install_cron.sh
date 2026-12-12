#!/usr/bin/env bash
# Install (or replace) the SAIF schedule on the Pi. Run from inside the repo:  bash install_cron.sh
#   Sun 17:00, 21:00  auto: first consensus lines for next week -> SAIF entries lock at first sight (saif_policy.py)
#   Mon 9:00       monday mode: pull, grade last week, update performance, build + publish board
#   Tue-Fri 9:00   daily: injuries + odds (+ light CFBD refresh), rebuild + publish board
#   Mon-Fri 18:00  evening rebuild: more line snapshots for movement/CLV research
#   Sat 8:00       daily, earlier for noon kickoffs
#   every 30 min 11:00-23:30   closing-line snapshot (only calls the API when a game kicks off within 35 min)
#   daily 10:15    college basketball dry run (cbb/run_cbb.py): entry lines, grading, docs/cbb.html
#   22:00, 07:00   CBB early totals snapshots for the timing test (1 credit each)
#   every 15 min 11:00-23:45   CBB timestamped close snapshot (only calls the API when a game tips
#                  within 30 min, max one call per 45 min, paused below 150 credits)
# All times America/New_York.
#   bash install_cron.sh --no-football   off-season: basketball jobs only (football jobs removed; rerun without the flag to restore)
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p logs
chmod +x run_week.sh
BASE="cd $PWD && . .venv/bin/activate"
FB=1; [ "${1:-}" = "--no-football" ] && FB=0
( crontab -l 2>/dev/null | grep -v -e 'run_week.sh' -e 'snapshot_close.py' -e 'run_cbb.py' -e 'snapshot_cbb_close.py' -e 'early_snapshot.py' -e '^CRON_TZ=' -e 'football paused' || true ;
  echo "CRON_TZ=America/New_York"
  if [ "$FB" = 1 ]; then
    echo "0 17,21 * * 0 $BASE && ./run_week.sh auto --push >> logs/run.log 2>&1"
    echo "0 18 * * 1-5 $BASE && ./run_week.sh auto --push >> logs/run.log 2>&1"
    echo "0 9 * * 1 $BASE && ./run_week.sh monday --push >> logs/run.log 2>&1"
    echo "0 9 * * 2-5 $BASE && ./run_week.sh auto --push >> logs/run.log 2>&1"
    echo "0 8 * * 6 $BASE && ./run_week.sh auto --push >> logs/run.log 2>&1"
    echo "*/30 11-23 * * * $BASE && python3 snapshot_close.py >> logs/close.log 2>&1"
  else echo "# football paused (off-season): bash install_cron.sh to restore"; fi
  echo "15 10 * * * $BASE && python3 cbb/run_cbb.py --push >> logs/cbb.log 2>&1"
  echo "*/15 11-23 * * * $BASE && python3 cbb/snapshot_cbb_close.py >> logs/cbb_close.log 2>&1"
  echo "0 22 * * * $BASE && python3 cbb/early_snapshot.py night_before_22 >> logs/cbb_early.log 2>&1"
  echo "0 7 * * * $BASE && python3 cbb/early_snapshot.py early_07 >> logs/cbb_early.log 2>&1" ) | crontab -
echo "Cron installed:"
crontab -l

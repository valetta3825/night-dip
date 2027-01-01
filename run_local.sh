#!/bin/zsh
# 사용: run_local.sh 1 (새벽 1시 시트) | run_local.sh 2 (0~3시 1종목 시트)
cd /Users/jun-il/night-dip || exit 1
mkdir -p logs
{
  date
  /usr/bin/git pull -q --rebase
  if [[ $1 == 1 ]]; then /opt/homebrew/bin/python3 -I update.py || exit 1; f=docs/data.json
  else /opt/homebrew/bin/python3 -I update2.py || exit 1; f=docs/data2.json; fi
  /usr/bin/git add $f
  /usr/bin/git diff --cached --quiet || { /usr/bin/git commit -qm "local$1 $(date +%F_%H%M)"; for n in 1 2 3; do { /usr/bin/git pull -q --rebase -X theirs || /usr/bin/git rebase --abort; } && /usr/bin/git push -q && break; sleep 20; done; }
} >> logs/run_$(date +%Y%m%d).log 2>&1

#!/usr/bin/env python3
"""새벽 1시 -7% 매수 시나리오: 업비트 4시간봉으로 신호를 계산해 docs/data.json을 갱신한다.
이미 기록된 날짜는 남겨 두고(33일이 지나도 누적), 최근 33일은 다시 계산해 덮어쓴다."""
import json, os, time, urllib.request, urllib.error, datetime as dt

DROP, TP = -7.0, 3.0
SPIKE_UP, SPIKE_OFF = 50.0, -25.0  # 24시간 안에 +50% 이상 급등 후 고점 대비 -25% 이상이면 '급등 후 하락'
STABLE = {'KRW-USDT', 'KRW-USDC', 'KRW-RLUSD', 'KRW-USD1', 'KRW-USDS', 'KRW-USDE'}
API = 'https://api.upbit.com/v1'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'docs', 'data.json')


def get(url, tries=6):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': 'night-dip'})
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(0.6 * (i + 1)); continue
            if i == tries - 1: raise
            time.sleep(0.5 * (i + 1))
        except Exception:
            if i == tries - 1: raise
            time.sleep(0.5 * (i + 1))


P = lambda s: dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%S')
S = lambda t: t.strftime('%Y-%m-%dT%H:%M:%S')


def main():
    old = {'days': {}}
    if os.path.exists(OUT):
        old = json.load(open(OUT))
    now = dt.datetime.utcnow() + dt.timedelta(hours=9)
    nows = S(now)
    mk = [x for x in get(API + '/market/all?isDetails=true')
          if x['market'].startswith('KRW-') and x['market'] not in STABLE]
    days = {}
    for x in mk:
        try:
            c = get(f"{API}/candles/minutes/240?market={x['market']}&count=200")
        except Exception:
            continue
        time.sleep(0.11)
        c = c[::-1]
        idx = {k['candle_date_time_kst']: k for k in c}
        warn = bool((x.get('market_event') or {}).get('warning'))
        for k in c:
            t = k['candle_date_time_kst']
            if t[11:13] != '21': continue
            end = P(t) + dt.timedelta(hours=4)
            if end > now: continue
            drop = (k['trade_price'] / k['opening_price'] - 1) * 100
            if drop > DROP: continue
            entry = k['trade_price']
            target = float('%.6g' % (entry * (1 + TP / 100)))
            pre = [idx[q] for q in (S(P(t) - dt.timedelta(hours=4 * i)) for i in range(5, -1, -1)) if q in idx]
            base, peak = pre[0]['opening_price'], max(q['high_price'] for q in pre)
            up, off = (peak / base - 1) * 100, (entry / peak - 1) * 100
            hit = mx = last = None; n = 0
            for h in range(6):
                kt = end + dt.timedelta(hours=4 * h)
                if kt + dt.timedelta(hours=4) > now: break
                n += 1
                q = idx.get(S(kt))
                if q:
                    mx = max(mx or 0, q['high_price']); last = q['trade_price']
                    if hit is None and q['high_price'] >= target: hit = S(kt)
            days.setdefault(end.strftime('%Y-%m-%d'), []).append(dict(
                market=x['market'], name=x['korean_name'], warn=warn, drop=round(drop, 3),
                entry=entry, target=target, up=round(up, 1), off=round(off, 1),
                spike=up >= SPIKE_UP and off <= SPIKE_OFF, hit=hit, maxHi=mx, last=last,
                done=hit is not None or n == 6, n=n))
    today = now.strftime('%Y-%m-%d')
    want = sorted({s['market'] for v in days.values() for s in v if not s['done']}
                  | {s['market'] for s in days.get(today, [])})
    tick = {}
    for i in range(0, len(want), 50):
        for z in get(API + '/ticker?markets=' + ','.join(want[i:i + 50])):
            tick[z['market']] = z['trade_price']
    merged = dict(old.get('days', {}))
    for d, sigs in days.items():
        prev = {s['market']: s for s in merged.get(d, [])}
        for s in sigs:
            p = prev.get(s['market'], {})
            if p.get('spike'): s['spike'], s['up'], s['off'] = True, p['up'], p['off']  # 조회 범위 끝에서 판정이 풀리지 않게
            if p.get('check') is not None:
                s['check'], s['checkAt'] = p['check'], p.get('checkAt')
            elif d == today and nows[11:13] in ('01', '02') and s['market'] in tick:
                s['check'], s['checkAt'] = tick[s['market']], nows[11:16]  # 01:10 무렵 실제 가격
            if not s['done'] and s['market'] in tick:
                s['live'] = tick[s['market']]
        sigs.sort(key=lambda s: s['drop'])
        merged[d] = sigs
    json.dump({'updatedAt': nows, 'markets': len(mk), 'days': dict(sorted(merged.items()))},
              open(OUT, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(nows, 'markets', len(mk), 'today', len(days.get(today, [])))


main()

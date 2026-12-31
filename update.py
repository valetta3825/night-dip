#!/usr/bin/env python3
"""새벽 1시 -7% 매수 시나리오: 업비트 4시간봉으로 신호를 계산해 docs/data.json을 갱신한다.
이미 기록된 날짜는 남겨 두고(33일이 지나도 누적), 최근 33일은 다시 계산해 덮어쓴다."""
import json, os, time, urllib.request, urllib.error, datetime as dt

DROP, TP = -7.0, 3.0
SPIKE_UP, SPIKE_OFF = 50.0, -25.0  # 24시간 안에 +50% 이상 급등 후 고점 대비 -25% 이상이면 '급등 후 하락'
STABLE = {'KRW-USDT', 'KRW-USDC', 'KRW-RLUSD', 'KRW-USD1', 'KRW-USDS', 'KRW-USDE'}
API = 'https://api.upbit.com/v1'
# 도달 가능성 점수: 2018·2019·2022·2023·2026년 1시간봉 백테스트(1,264건)로 만든 구간별 가중치.
# 7일 수익률·7일 범위 내 위치·직전 24시간 급등폭·거래량 배수·24시간 거래대금. 점수로 상/중/하 등급을 매긴다.
import math
MODEL = {'ret7': ([-0.1231, 0.08], [-0.165, -0.244, 0.465]), 'pos7': ([0.1281, 0.4165], [-0.332, 0.026, 0.341]),
         'pump': ([0.0573, 0.2158], [-0.342, -0.107, 0.530]), 'vs': ([1.09, 2.569], [0.266, 0.169, -0.392]),
         'v24': ([3.492e9, 3.935e10], [-0.277, -0.084, 0.402])}
BASE, CUT = 0.742, [0.581, 1.387]  # 점수 하위 40% = 하, 중간 20% = 중, 상위 40% = 상
GRADE = {'상': 83, '중': 76, '하': 64}  # 과거 등급별 +3% 도달률(%)


def score(c, i):
    """c: 오래된 순 4시간봉, i: 21시 봉 위치. 점수와 등급. 데이터가 모자라면 None."""
    if i < 42: return None, None
    k = c[i]; cl = k['trade_price']; w = c[i - 41:i + 1]; lo = min(q['low_price'] for q in w); hi = max(q['high_price'] for q in w)
    vol = [q['candle_acc_trade_price'] for q in c[i - 5:i + 1]]
    f = dict(ret7=cl / c[i - 42]['trade_price'] - 1, pos7=(cl - lo) / (hi - lo + 1e-12),
             pump=max(q['high_price'] for q in c[i - 6:i]) / c[i - 6]['opening_price'] - 1,
             vs=vol[-1] / (sum(vol[:-1]) / 5 + 1), v24=sum(vol))
    z = math.log(BASE / (1 - BASE)) + sum(w3[0 if f[n] < t[0] else 1 if f[n] < t[1] else 2] for n, (t, w3) in MODEL.items())
    return round(z, 3), '하' if z < CUT[0] else '중' if z < CUT[1] else '상'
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


def real(m, end, idx, now):
    """01:10 가격에 샀다고 보고, 그 뒤 체결된 고가로만 +3% 도달을 판정한다(01시 직후 급등 제외)."""
    e10 = end + dt.timedelta(minutes=10)
    if now < e10: return None
    to = (end + dt.timedelta(hours=-5)).strftime('%Y-%m-%dT%H:%M:%SZ')  # KST end+4h → UTC
    c = get(f"{API}/candles/minutes/5?market={m}&to={to}&count=48")[::-1]
    time.sleep(0.11)
    pre = [k for k in c if k['candle_date_time_kst'] < S(e10)]
    post = [k for k in c if k['candle_date_time_kst'] >= S(e10)]
    if not pre: return None
    e = pre[-1]['trade_price']
    tgt = float('%.6g' % (e * (1 + TP / 100)))
    hit = mx = None; last = e; n = 0
    def see(k, t):
        nonlocal hit, mx, last
        mx = max(mx or 0, k['high_price']); last = k['trade_price']
        if hit is None and k['high_price'] >= tgt: hit = t
    for k in post: see(k, k['candle_date_time_kst'])
    for h in range(1, 6):
        kt = end + dt.timedelta(hours=4 * h)
        if kt + dt.timedelta(hours=4) > now: break
        n += 1
        if S(kt) in idx: see(idx[S(kt)], S(kt))
    return dict(rEntry=e, rTarget=tgt, rHit=hit, rMax=mx, rLast=last, rDone=hit is not None or n == 5)


def main():
    old = {'days': {}}
    if os.path.exists(OUT):
        old = json.load(open(OUT))
    now = dt.datetime.utcnow() + dt.timedelta(hours=9)
    nows = S(now)
    mk = [x for x in get(API + '/market/all?isDetails=true')
          if x['market'].startswith('KRW-') and x['market'] not in STABLE]
    days = {}; cand = []
    oldmap = {(d, z['market']): z for d, v in old.get('days', {}).items() for z in v}
    for x in mk:
        try:
            c = get(f"{API}/candles/minutes/240?market={x['market']}&count=200")
        except Exception:
            continue
        time.sleep(0.11)
        c = c[::-1]
        idx = {k['candle_date_time_kst']: k for k in c}
        warn = bool((x.get('market_event') or {}).get('warning'))
        for i, k in enumerate(c):
            t = k['candle_date_time_kst']
            if t[11:13] != '21': continue
            end = P(t) + dt.timedelta(hours=4)
            drop = (k['trade_price'] / k['opening_price'] - 1) * 100
            if drop > DROP: continue
            entry = k['trade_price']
            sc, gr = score(c, i)
            pre = [idx[q] for q in (S(P(t) - dt.timedelta(hours=4 * i)) for i in range(5, -1, -1)) if q in idx]
            base, peak = pre[0]['opening_price'], max(q['high_price'] for q in pre)
            up, off = (peak / base - 1) * 100, (entry / peak - 1) * 100
            if end > now:  # 아직 진행 중인 21시 봉 = 다음 01시 후보
                cand.append(dict(market=x['market'], name=x['korean_name'], warn=warn, drop=round(drop, 2),
                                 price=entry, spike=up >= SPIKE_UP and off <= SPIKE_OFF, sc=sc, grade=gr))
                continue
            target = float('%.6g' % (entry * (1 + TP / 100)))
            hit = mx = last = None; n = 0
            for h in range(6):
                kt = end + dt.timedelta(hours=4 * h)
                if kt + dt.timedelta(hours=4) > now: break
                n += 1
                q = idx.get(S(kt))
                if q:
                    mx = max(mx or 0, q['high_price']); last = q['trade_price']
                    if hit is None and q['high_price'] >= target: hit = S(kt)
            d = end.strftime('%Y-%m-%d'); p = oldmap.get((d, x['market']), {})
            if p.get('rDone'):
                r = {q: p.get(q) for q in ('rEntry', 'rTarget', 'rHit', 'rMax', 'rLast', 'rDone')}
            else:
                try: r = real(x['market'], end, idx, now) or {}
                except Exception: r = {}
            days.setdefault(d, []).append(dict(**r,
                market=x['market'], name=x['korean_name'], warn=warn, drop=round(drop, 3),
                entry=entry, target=target, up=round(up, 1), off=round(off, 1),
                spike=up >= SPIKE_UP and off <= SPIKE_OFF, hit=hit, maxHi=mx, last=last,
                done=hit is not None or n == 6, n=n, sc=sc, grade=gr))
    today = now.strftime('%Y-%m-%d')
    want = sorted({s['market'] for v in days.values() for s in v if not s.get('rDone')}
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
            if not s.get('rDone') and s['market'] in tick:
                s['live'] = tick[s['market']]
        sigs.sort(key=lambda s: s['drop'])
        merged[d] = sigs
    cand.sort(key=lambda z: -(z['sc'] if z['sc'] is not None else -99))
    json.dump({'updatedAt': nows, 'markets': len(mk), 'cand': {'at': nows, 'list': cand} if nows[11:13] in ('21', '22', '23', '00') else None, 'days': dict(sorted(merged.items()))},
              open(OUT, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(nows, 'markets', len(mk), 'today', len(days.get(today, [])))


main()

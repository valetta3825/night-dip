#!/usr/bin/env python3
"""밤 0~3시 눌림 1종목 시트: 업비트 1시간봉으로 신호와 1순위를 계산해 docs/data2.json을 갱신한다.
규칙: 0·1·2·3시 정각, 직전 4시간 -7% 이하 + 24시간 거래대금 5억 이상 코인 중
직전 4시간 거래량 배수가 가장 낮은 1개를 그 시각 시가로 매수, 익절 +5% / 손절 -7% / 24시간.
보유 중이면 새 신호는 건너뛴다. 끝난 신호는 그대로 두고 최근 7일은 다시 계산한다."""
import json, os, time, urllib.request, urllib.error, datetime as dt, statistics as st

PRE = -0.04  # 예상 후보로 보여 줄 4시간 하락 기준
DROP, TP, SL, HOLD, VMIN, A7 = -0.07, 0.05, -0.07, 24, 5e8, -0.087
STABLE = {'KRW-USDT', 'KRW-USDC', 'KRW-RLUSD', 'KRW-USD1', 'KRW-USDS', 'KRW-USDE'}
API = 'https://api.upbit.com/v1'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'docs', 'data2.json')
H1 = dt.timedelta(hours=1)
# 등급: 2018·2019·2022·2023·2026년 1시간봉 백테스트 2,472건으로 만든 구간별 가중치(7일 수익률, 7일 범위 내 위치, 거래량 배수).
# 과거 '익절이 손절보다 먼저' 비율: 상 59%, 중 54%, 하 45%.
MODEL = {'ret7': ([-0.1092, 0.0988], [-0.180, -0.112, 0.296]), 'pos7': ([0.160, 0.444], [-0.272, -0.025, 0.301]),
         'vs': ([1.139, 2.702], [0.127, 0.058, -0.184])}
BASE, CUT = 0.529, [-0.140, 0.204]


def grade(f):
    import math
    z = math.log(BASE / (1 - BASE)) + sum(w[0 if f[n] < t[0] else 1 if f[n] < t[1] else 2] for n, (t, w) in MODEL.items())
    return round(z, 3), '하' if z < CUT[0] else '중' if z < CUT[1] else '상'
P = lambda s: dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%S')
S = lambda t: t.strftime('%Y-%m-%dT%H:%M:%S')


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


def bars(m):
    """1시간봉 약 400개, 오래된 것부터. (kst, 시가, 고가, 저가, 종가, 거래대금)"""
    out, to = [], ''
    for _ in range(2):
        c = get(f"{API}/candles/minutes/60?market={m}&count=200" + (f"&to={to}" if to else ''))
        time.sleep(0.11)
        if not c: break
        out += c; to = c[-1]['candle_date_time_utc'] + 'Z'
    b = {k['candle_date_time_kst']: (k['candle_date_time_kst'], k['opening_price'], k['high_price'],
                                      k['low_price'], k['trade_price'], k['candle_acc_trade_price']) for k in out}
    return [b[t] for t in sorted(b)]


def main():
    old = json.load(open(OUT)) if os.path.exists(OUT) else {}
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=9)
    nows, since = S(now), S(now - dt.timedelta(days=7))
    mk = [x for x in get(API + '/market/all?isDetails=true')
          if x['market'].startswith('KRW-') and x['market'] not in STABLE]
    B, sigs, pre = {}, [], []
    for x in mk:
        try: h = bars(x['market'])
        except Exception: continue
        B[x['market']] = h
        if x['market'] == 'KRW-BTC': continue
        warn = bool((x.get('market_event') or {}).get('warning'))
        for sess, hrs in (('n', (0, 1, 2, 3)), ('d', (12, 13, 14, 15))):  # 밤 / 낮(관찰용), 코인 중복 제거는 따로
          last = -99
          for k in range(24, len(h)):
            t = h[k][0]
            if t < since or int(t[11:13]) not in hrs: continue
            if P(h[k - 1][0]) != P(t) - H1: continue  # 바로 앞 봉이 비어 있으면 건너뜀
            v24 = sum(z[5] for z in h[k - 24:k])
            drop = h[k - 1][4] / h[k - 4][1] - 1
            if v24 < VMIN or drop > DROP or k - last < 24: continue
            last = k; ep = h[k][1]
            vs = sum(z[5] for z in h[k - 4:k]) / (sum(z[5] for z in h[k - 24:k - 4]) / 5 + 1)
            sc = gr = None
            if k >= 168:
                lo, hi, c1 = min(z[3] for z in h[k - 168:k]), max(z[2] for z in h[k - 168:k]), h[k - 1][4]
                sc, gr = grade(dict(ret7=c1 / h[k - 168][4] - 1, pos7=(c1 - lo) / (hi - lo + 1e-12), vs=vs))
            pk = max(z[2] for z in h[k - 24:k])  # 급등 후 하락: 24시간 안에 +50% 이상 올랐다가 고점 대비 -25% 이하
            spike = pk / h[k - 24][1] - 1 >= 0.5 and h[k - 1][4] / pk - 1 <= -0.25
            ma24 = h[k - 1][4] / (sum(z[4] for z in h[k - 24:k]) / 24) - 1  # 24시간 종가 평균 대비
            s = dict(t=t, market=x['market'], name=x['korean_name'], warn=warn, spike=spike, ma24=round(ma24 * 100, 2), drop=round(drop * 100, 2),
                     v24=round(v24 / 1e8, 1), vs=round(vs, 2), sc=sc, grade=gr,
                     entry=ep, tp=float('%.6g' % (ep * (1 + TP))), sl=float('%.6g' % (ep * (1 + SL))),
                     status='open', ex=None, ret=None, mx=None, live=h[-1][4], sess=sess)
            n = 0
            for j in range(k, min(k + HOLD, len(h))):
                if P(h[j][0]) + H1 > now: break  # 아직 안 끝난 봉
                n += 1; s['mx'] = max(s['mx'] or 0, h[j][2])
                if h[j][3] <= s['sl']: s.update(status='sl', ex=h[j][0], ret=SL); break
                if h[j][2] >= s['tp']: s.update(status='tp', ex=h[j][0], ret=TP); break
            else:
                if n == HOLD:
                    j = k + HOLD - 1; s.update(status='exp', ex=h[j][0], ret=round(h[j][4] / ep - 1, 4))
            sigs.append(s)
        # 예상 후보: 지금 진행 중인 봉까지 4시간 하락을 계산해, 이번 봉이 지금 가격으로 끝나면 다음 정각 신호가 될지 본다
        if len(h) >= 169 and h[-1][0] == S(now.replace(minute=0, second=0, microsecond=0)):
            c1, v24 = h[-1][4], sum(z[5] for z in h[-24:]); drop = c1 / h[-4][1] - 1
            if v24 >= VMIN and drop <= PRE:
                vs = sum(z[5] for z in h[-4:]) / (sum(z[5] for z in h[-24:-4]) / 5 + 1)
                lo, hi = min(z[3] for z in h[-168:]), max(z[2] for z in h[-168:])
                sc, gr = grade(dict(ret7=c1 / h[-168][4] - 1, pos7=(c1 - lo) / (hi - lo + 1e-12), vs=vs))
                pk = max(z[2] for z in h[-24:])
                pre.append(dict(market=x['market'], name=x['korean_name'], warn=warn, drop=round(drop * 100, 2), v24=round(v24 / 1e8, 1),
                                vs=round(vs, 2), sc=sc, grade=gr, live=c1, ma24=round((c1 / (sum(z[4] for z in h[-24:]) / 24) - 1) * 100, 2),
                                spike=pk / h[-24][1] - 1 >= 0.5 and c1 / pk - 1 <= -0.25))

    def alt7(t):  # t 시각 직전 봉 기준 알트 7일 수익률 중간값
        r = []
        for m, h in B.items():
            if m == 'KRW-BTC': continue
            ix = {z[0]: i for i, z in enumerate(h)}.get(S(P(t) - H1))
            if ix is None or ix < 168 or sum(z[5] for z in h[ix - 23:ix + 1]) < VMIN: continue
            r.append(h[ix][4] / h[ix - 168][4] - 1)
        return round(st.median(r) * 100, 2) if len(r) >= 5 else None

    def btcvs(t):
        h = B.get('KRW-BTC', []); ix = {z[0]: i for i, z in enumerate(h)}.get(S(P(t) - H1))
        if ix is None or ix < 72: return None
        return round(sum(z[5] for z in h[ix - 3:ix + 1]) / (sum(z[5] for z in h[ix - 71:ix + 1]) / 18), 2)

    hours = sorted({s['t'] for s in sigs}); reg = {t: (alt7(t), btcvs(t)) for t in hours}
    for s in sigs: s['alt7'], s['bvs'] = reg[s['t']]

    prev = {(s['t'], s['market']): s for s in old.get('sigs', [])}
    keep = [s for k, s in prev.items() if k[0] < since or s['status'] != 'open' and k not in {(z['t'], z['market']) for z in sigs}]
    for s in sigs:  # 이미 끝난 결과는 덮어쓰지 않는다
        p = prev.get((s['t'], s['market']))
        if p and p['status'] != 'open': s.update({q: p[q] for q in ('status', 'ex', 'ret', 'mx', 'alt7', 'bvs') if q in p})
    allsig = sorted(keep + sigs, key=lambda s: (s['t'], s['vs']))
    # 1순위: 보유 중이 아닐 때 그 시각 후보 중 거래량 배수가 가장 낮은 1개 (투자유의·하 등급·급등 후 하락 제외)
    for s in allsig: s['pick'] = False; s.setdefault('sess', 'n')
    for sess in ('n', 'd'):
      free = ''; hold = False; ss = [s for s in allsig if s['sess'] == sess]
      for t in sorted({s['t'] for s in ss}):
        if hold or t <= free: continue
        c = [s for s in ss if s['t'] == t and not s['warn'] and s.get('grade') != '하' and not s.get('spike')]  # 투자유의·하 등급·급등 후 하락 제외
        if not c: continue
        p = min(c, key=lambda s: s['vs']); p['pick'] = True
        if p['status'] == 'open': hold = True
        else: free = p['ex']
      if sess == 'n': nhold = hold
    cur = S(now.replace(minute=0, second=0, microsecond=0))
    json.dump({'updatedAt': nows, 'markets': len(mk), 'now': {'alt7': alt7(S(now.replace(minute=0, second=0, microsecond=0) + H1)), 'bvs': btcvs(S(now.replace(minute=0, second=0, microsecond=0) + H1))},
               'holding': nhold, 'sigs': allsig,
               'preAt': S(now.replace(minute=0, second=0, microsecond=0) + H1), 'pre': sorted(pre, key=lambda p: p['drop'])},
              open(OUT, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(nows, 'markets', len(mk), 'sigs', len(sigs), 'hold', nhold, cur)


main()

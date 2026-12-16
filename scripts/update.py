import argparse, datetime as dt, io, re, time
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1]
BASE='2026-10-06'
S = requests.Session()

S.headers.update({
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/131.0.0.0 Safari/537.36'
    ),
    'Accept': 'application/json, text/html, */*',
    'Accept-Language': 'zh-TW,zh;q=0.9,en;q=0.8'
})


def get(url, params):
    last_error = None
    is_tpex = 'tpex.org.tw' in url

    for attempt in range(1, 4):
        try:
            # 櫃買中心使用較長的請求間隔
            delay = 10 * attempt if is_tpex else 3 * attempt
            time.sleep(delay)

            print(f'[REQUEST {attempt}/3] {url}', flush=True)

            r = S.get(
                url,
                params=params,
                timeout=(15, 90 if is_tpex else 45),
                headers={'Connection': 'close'}
            )

            print(f'[URL] {r.url}', flush=True)
            print(f'[HTTP] {r.status_code}', flush=True)
            print(
                f'[CONTENT TYPE] {r.headers.get("Content-Type")}',
                flush=True
            )
            print(f'[RESPONSE] {r.text[:300]}', flush=True)

            r.raise_for_status()

            if (
                params.get('response') == 'json'
                or params.get('o') == 'json'
            ):
                r.json()

            return r

        except (requests.RequestException, ValueError) as e:
            last_error = e
            print(f'[ERROR] {e}', flush=True)

    raise RuntimeError(
        f'Data request failed: {url} | {last_error}'
    )

def number(v):
    x=float(str(v).replace(',','').strip()); assert x>0; return x

def roc(d): return f'{d.year-1911}/{d.month:02}/{d.day:02}'
def dateparse(v):
    a,b,c=map(int,str(v).strip().split('/')); return dt.date(a+1911 if a<1911 else a,b,c)
def indices(month):
    j=get('https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST',{'date':month.strftime('%Y%m%d'),'response':'json'}).json()
    if j.get('stat')!='OK': raise ValueError(j.get('stat'))
    return {dateparse(r[0]):number(r[4]) for r in j['data']}
def otc_indices(month):
    j=get('https://www.tpex.org.tw/web/stock/aftertrading/daily_trading_index/st41_result.php',{'l':'zh-tw','d':roc(month)[:6],'o':'json'}).json()
    rows=j.get('aaData') or j.get('data') or (j.get('tables') or [{}])[0].get('data')
    if not rows: raise ValueError('OTC index empty')
    return {dateparse(r[0]):number(r[4]) for r in rows}
def margin(d,market):
    if market=='taiex':
        r=get('https://www.twse.com.tw/exchangeReport/MI_MARGN',{'date':d.strftime('%Y%m%d'),'response':'html','selectType':'MS'})
    else:
        r=get('https://www.tpex.org.tw/web/stock/margin_trading/margin_balance/margin_bal_result.php',{'l':'zh-tw','o':'htm','d':roc(d)})
    soup=BeautifulSoup(r.content,'html.parser'); txt=soup.get_text(' ',strip=True)
    if not any(x in txt for x in [roc(d),d.strftime('%Y/%m/%d'),f'{d.year-1911}年{d.month:02}月{d.day:02}日',f'{d.year-1911}年{d.month}月{d.day}日']): raise ValueError(f'{market} date not confirmed {d}')
    for tr in soup.select('tr'):
        cells=[c.get_text(strip=True) for c in tr.find_all(['td','th'],recursive=False)]
        if cells and re.search(r'融資(?:金額|金)\s*[（(][仟千]元[）)]',cells[0]):
            # TWSE: buy,sell,repay,previous,current; OTC: previous,buy,sell,repay,current
            vals=[c for c in cells[1:] if re.fullmatch(r'[\d,]+',c)]
            if len(vals)!=5: raise ValueError(f'Unexpected margin row {cells}')
            return number(vals[4])/100000,number(vals[3 if market=='taiex' else 0])/100000
    raise ValueError(f'{market} amount row missing {d}')
def calc(df):
    df=df.sort_index(); p=df['收盤指數']; m=df['融資餘額']; first=df.iloc[0].copy()
    df['指數日變動']=p.diff();df['指數日%']=p.pct_change()*100;df['融資日變動']=m.diff();df['融資日%']=m.pct_change()*100
    for c in ['指數日變動','指數日%','融資日變動','融資日%']: df.loc[df.index[0],c]=first.get(c)
    df['指數累計%']=(p/p.iloc[0]-1)*100;df['融資累計%']=(m/m.iloc[0]-1)*100;df['背離pp']=df['融資累計%']-df['指數累計%'];return df

def load():
    out={k:pd.read_csv(ROOT/'data'/f'{k}.csv',index_col='日期') for k in ['taiex','otc']}; validate(out);return out

def validate(out):
    a,b=out.values(); assert a.index.equals(b.index) and a.index.is_unique and a.index.is_monotonic_increasing and a.index[0]==BASE
    for f in out.values(): assert (f[['收盤指數','融資餘額']]>0).all().all() and f[['收盤指數','融資餘額']].notna().all().all()

def update(out):
    today=dt.datetime.now(ZoneInfo('Asia/Taipei')).date(); last=dt.date.fromisoformat(out['taiex'].index[-1]); start=max(dt.date.fromisoformat(BASE),last-dt.timedelta(days=7)); month=start.replace(day=1); ix={k:{} for k in out}
    while month<=today:
        ix['taiex'].update(indices(month));ix['otc'].update(otc_indices(month));month=(month.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
    days=sorted(d for d in ix['taiex'] if start<=d<=today)
    for d in days:
        if d not in ix['otc']:
            print(
                f'[WAIT] OTC index missing {d}, '
                'waiting for official data publication.',
                flush=True
            )
            break
        key=d.isoformat(); amounts={k:margin(d,k) for k in out}
        for k,f in out.items():
            f.loc[key,['收盤指數','融資餘額']]=[ix[k][d],amounts[k][0]]
            # Use prior balance only if previous official session is known and present.
            prev=max((x for x in ix[k] if x<d),default=None)
            if prev and prev.isoformat() in f.index: f.loc[prev.isoformat(),'融資餘額']=amounts[k][1]
    if not days: raise ValueError('No official sessions returned')
    return {k:calc(f) for k,f in out.items()}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--build-only',action='store_true');args=ap.parse_args();out=load()
    if not args.build_only: out=update(out)
    validate(out)
    from build import build
    html=build(out)
    if not args.build_only:
        for k,f in out.items(): f.to_csv(ROOT/'data'/f'{k}.csv',encoding='utf-8-sig')
    (ROOT/'website'/'index.html').write_text(html,encoding='utf-8')
    print('Success',len(out['taiex']),out['taiex'].index[-1])

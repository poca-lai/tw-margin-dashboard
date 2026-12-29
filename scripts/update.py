import argparse, datetime as dt, re, time
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1]
BASE='2026-10-06'
S=requests.Session(); S.headers.update({'User-Agent':'Mozilla/5.0','Accept-Language':'zh-TW,zh;q=0.9'})
RAW=['收盤指數','融資餘額','融券餘額','外資買進','外資賣出','外資買賣差額','當沖買進比重','當沖賣出比重']
def get(url,params):
    for i in range(3):
        try:
            time.sleep(3 if 'tpex.org.tw' in url else 1)
            r=S.get(url,params=params,timeout=(15,60)); r.raise_for_status(); return r
        except requests.RequestException:
            if i==2: raise
            time.sleep(5*(i+1))
def num(v):
    s=str(v).replace(',','').replace('%','').strip(); return float(s)
def roc(d): return f'{d.year-1911}/{d.month:02}/{d.day:02}'
def dateparse(v):
    a,b,c=map(int,str(v).strip().split('/')); return dt.date(a+1911 if a<1911 else a,b,c)
def indices(m,k):
    if k=='taiex':
        j=get('https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST',{'date':m.strftime('%Y%m%d'),'response':'json'}).json(); rows=j['data']
    else:
        j=get('https://www.tpex.org.tw/web/stock/aftertrading/daily_trading_index/st41_result.php',{'l':'zh-tw','d':roc(m)[:6],'o':'json'}).json(); rows=j.get('aaData') or j.get('data') or j['tables'][0]['data']
    return {dateparse(r[0]):num(r[4]) for r in rows}
def soup_for(url,params,d):
    s=BeautifulSoup(get(url,params).content,'html.parser'); t=s.get_text(' ',strip=True)
    if not any(x in t for x in [roc(d),d.strftime('%Y/%m/%d'),f'{d.year-1911}年{d.month:02}月{d.day:02}日',f'{d.year-1911}年{d.month}月{d.day}日']): raise ValueError(f'Date not confirmed: {d} {url}')
    return s
def rows(s):
    for tr in s.select('tr'):
        yield [c.get_text(' ',strip=True) for c in tr.find_all(['td','th'],recursive=False)]
def credit(d,k):
    if k=='taiex':
        s=soup_for('https://www.twse.com.tw/exchangeReport/MI_MARGN',{'date':d.strftime('%Y%m%d'),'response':'html','selectType':'MS'},d)
    else:
        s=soup_for('https://www.tpex.org.tw/web/stock/margin_trading/margin_balance/margin_bal_result.php',{'l':'zh-tw','o':'htm','d':roc(d)},d)
    found={}
    for r in rows(s):
        if not r: continue
        label=re.sub(r'\s','',r[0]); kind=None
        if re.fullmatch(r'融資(?:金額|金)[（(][仟千]元[）)]',label): kind='融資餘額'
        if re.fullmatch(r'融券(?:張數)?[（(]張[）)]',label): kind='融券餘額'
        if kind:
            vals=[num(x) for x in r[1:] if re.fullmatch(r'[\d,]+',x)]
            if len(vals)!=5: raise ValueError(f'Unexpected credit row {r}')
            scale=100000 if kind=='融資餘額' else 1
            found[kind]=(vals[4]/scale, vals[3 if k=='taiex' else 0]/scale)
    if '融資餘額' not in found: raise ValueError(f'Margin missing {k} {d}')
    return found

def calc(f):
    f=f.sort_index(); first=f.iloc[0].copy()
    for name,col in [('指數','收盤指數'),('融資','融資餘額'),('融券','融券餘額')]:
        p=f[col]; f[name+'日變動']=p.diff(); f[name+'日%']=p.pct_change(fill_method=None)*100
        for c in [name+'日變動',name+'日%']: f.loc[f.index[0],c]=first.get(c,float('nan'))
        f[name+'累計%']=(p/p.iloc[0]-1)*100 if pd.notna(p.iloc[0]) and p.iloc[0]!=0 else float('nan')
    f['背離pp']=f['融資累計%']-f['指數累計%']; f['融券背離pp']=f['融券累計%']-f['指數累計%']
    f['外資累計買賣差額']=f['外資買賣差額'].cumsum(skipna=False)
    return f

def load():
    out={k:pd.read_csv(ROOT/'data'/f'{k}.csv',index_col='日期') for k in ['taiex','otc']}
    for f in out.values():
        for c in RAW:
            if c not in f: f[c]=float('nan')
    return out

def validate(out):
    a,b=out.values()
    if not (a.index.equals(b.index) and a.index.is_unique and a.index.is_monotonic_increasing and a.index[0]==BASE): raise ValueError('History dates mismatch')
    for f in out.values():
        if not (f[['收盤指數','融資餘額']]>0).all().all(): raise ValueError('Invalid core data')

def update(out):
    today=dt.datetime.now(ZoneInfo('Asia/Taipei')).date(); last=dt.date.fromisoformat(out['taiex'].index[-1]); start=max(dt.date.fromisoformat(BASE),last-dt.timedelta(days=7)); month=start.replace(day=1); ix={k:{} for k in out}
    while month<=today:
        for k in out: ix[k].update(indices(month,k))
        month=(month.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
    for d in sorted(x for x in ix['taiex'] if start<=x<=today):
        if d not in ix['otc']: print(f'[WAIT] OTC index {d}',flush=True); break
        try: amounts={k:credit(d,k) for k in out}
        except Exception as e:
            print(f'[WAIT] credit {d}: {e}',flush=True); break
        for k,f in out.items():
            f.loc[d.isoformat(),'收盤指數']=ix[k][d]
            for c,(current,previous) in amounts[k].items():
                f.loc[d.isoformat(),c]=current
                prev=max((x for x in ix[k] if x<d),default=None)
                if prev and prev.isoformat() in f.index: f.loc[prev.isoformat(),c]=previous
        print(f'[UPDATED] {d}',flush=True)
    return out

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--build-only',action='store_true'); args=ap.parse_args()
    out=load(); validate(out)
    if not args.build_only: out=update(out)
    out={k:calc(f) for k,f in out.items()}; validate(out)
    from build import build
    html=build(out)
    if not args.build_only:
        for k,f in out.items(): f.to_csv(ROOT/'data'/f'{k}.csv',encoding='utf-8-sig')
    (ROOT/'website'/'index.html').write_text(html,encoding='utf-8')
    print('Success',len(out['taiex']),out['taiex'].index[-1],flush=True)

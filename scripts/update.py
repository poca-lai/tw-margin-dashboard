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
        if re.fullmatch(r'融券(?:張數)?[（(](?:張|交易單位)[）)]',label): kind='融券餘額'
        if kind:
            vals=[num(x) for x in r[1:] if re.fullmatch(r'[\d,]+',x)]
            if len(vals)!=5: raise ValueError(f'Unexpected credit row {r}')
            scale=100000 if kind=='融資餘額' else 1
            found[kind]=(vals[4]/scale, vals[3 if k=='taiex' else 0]/scale)
    if '融資餘額' not in found: raise ValueError(f'Margin missing {k} {d}')
    if '融券餘額' not in found:
        print(f'[WAIT SHORT] {k} {d}: labels={[r[0] for r in rows(s) if r and r[0].startswith("融券")][:10]}',flush=True)
    return found

def foreign(d,k):
    if k=='taiex':
        s=soup_for('https://www.twse.com.tw/rwd/zh/fund/BFI82U',{'dayDate':d.strftime('%Y%m%d'),'type':'day','response':'html'},d)
    else:
        s=soup_for('https://www.tpex.org.tw/web/stock/3insti/3insti_summary/3itrdsum_result.php',{'l':'zh-tw','t':'D','p':'1','d':roc(d),'o':'htm'},d)
    for table in s.select('table'):
        text=table.get_text(' ',strip=True); context=table.find_previous(['caption','h2','h3','h4']); text+=' '+(context.get_text(' ',strip=True) if context else '')
        # Never infer an unknown currency scale for OTC.
        unit=1e8 if k=='taiex' else None
        if k=='otc':
            header=re.sub(r'\s','', ' '.join(c.get_text(' ',strip=True) for c in table.select('th')))
            if re.search(r'買進金額[（(]元[）)]',header) and re.search(r'賣出金額[（(]元[）)]',header): unit=1e8
            for pat,scale in [(r'單位\s*[:：]?\s*[仟千]元',1e5),(r'單位\s*[:：]?\s*百萬元',100),(r'單位\s*[:：]?\s*元',1e8)]:
                if re.search(pat,text): unit=scale; break
        for r in rows(table):
            if len(r)!=4: continue
            label=re.sub(r'\s','',r[0]);
            if not ('外資' in label or '外國' in label) or ('自營商' in label and not ('不含' in label or '不包括' in label)): continue
            if k=='otc' and not re.search(r'不(?:含|包括).*自營',label): continue
            if unit is None: raise ValueError(f'OTC foreign currency unit not confirmed; header={header}')
            a,b,c=map(num,r[1:]);
            if a<0 or b<0 or abs(a-b-c)>1: raise ValueError(f'Foreign totals inconsistent {r}')
            return dict(zip(RAW[3:6],[a/unit,b/unit,c/unit]))
    raise ValueError(f'Foreign row missing {k} {d}')
def daytrade_month(m,k):
    if k=='taiex':
        s=BeautifulSoup(get('https://www.twse.com.tw/exchangeReport/TWTB4U2',{'date':m.strftime('%Y%m%d'),'response':'html','stockNo':''}).content,'html.parser')
    else:
        # Legacy TPEx monthly report: endpoint must be verified in Actions.
        s=BeautifulSoup(get('https://www.tpex.org.tw/web/stock/trading/intraday_stat/intraday_trading_stat_result.php',{'l':'zh-tw','d':roc(m)[:6],'t':'M','o':'htm'}).content,'html.parser')
    out={}
    for table in s.select('table'):
        headers=re.sub(r'\s','', ' '.join(c.get_text() for c in table.select('th')))
        if '總買進成交金額占市場比重' not in headers or '總賣出成交金額占市場比重' not in headers: continue
        for r in rows(table):
            if len(r)!=7: continue
            try: d=dateparse(r[0]); a,b=num(r[4]),num(r[6])
            except (ValueError,TypeError): continue
            if d.year==m.year and d.month==m.month and 0<=a<=100 and 0<=b<=100: out[d]=(a,b)
    if not out: raise ValueError(f'Daytrade monthly report missing {k} {m}')
    return out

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
    today=dt.datetime.now(ZoneInfo('Asia/Taipei')).date()
    base=dt.date.fromisoformat(BASE); month=base.replace(day=1)
    ix={k:{} for k in out}; day={k:{} for k in out}
    while month<=today:
        for k in out:
            ix[k].update(indices(month,k))
            try: day[k].update(daytrade_month(month,k))
            except Exception as e: print(f'[WAIT DAYTRADE] {k} {month}: {e}',flush=True)
        month=(month.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
    for d in sorted(x for x in ix['taiex'] if base<=x<=today):
        key=d.isoformat(); recent=d>=today-dt.timedelta(days=7)
        if d not in ix['otc']: print(f'[WAIT INDEX] {d}',flush=True); continue
        core={}
        for k,f in out.items():
            if key not in f.index or recent or pd.isna(f.loc[key,'融券餘額']):
                try: core[k]=credit(d,k)
                except Exception as e: print(f'[WAIT CREDIT] {k} {d}: {e}',flush=True)
        if key not in out['taiex'].index and len(core)!=2: continue
        for k,f in out.items():
            f.loc[key,'收盤指數']=ix[k][d]
            for c,(current,previous) in core.get(k,{}).items():
                f.loc[key,c]=current
                prev=max((x for x in ix[k] if x<d),default=None)
                if prev and prev.isoformat() in f.index: f.loc[prev.isoformat(),c]=previous
                if key==BASE and previous>0:
                    name='融資' if c=='融資餘額' else '融券'
                    f.loc[key,name+'日變動']=current-previous
                    f.loc[key,name+'日%']=(current/previous-1)*100
            if recent or f.loc[key,RAW[3:6]].isna().any():
                try:
                    for c,v in foreign(d,k).items(): f.loc[key,c]=v
                except Exception as e: print(f'[WAIT FOREIGN] {k} {d}: {e}',flush=True)
            if d in day[k]: f.loc[key,RAW[6:8]]=day[k][d]
            elif recent or f.loc[key,RAW[6:8]].isna().any(): print(f'[WAIT DAYTRADE DATE] {k} {d}',flush=True)
        print(f'[UPDATED] {d}',flush=True)
    for k,f in out.items():
        for c in RAW: print(f'[COVERAGE] {k} {c}: {f[c].notna().sum()}/{len(f)} latest={f[c].last_valid_index()}',flush=True)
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

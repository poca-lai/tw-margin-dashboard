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
INSTITUTIONS=['外資','投信','自營商']
INST=[n+c for n in INSTITUTIONS for c in ['買進','賣出','買賣差額']]
RAW += INST[3:]
def get(url,params):
    for i in range(2):
        try:
            time.sleep(3 if 'tpex.org.tw' in url else 1)
            r=S.get(url,params=params,timeout=(8,20)); r.raise_for_status(); return r
        except requests.RequestException:
            if i==1: raise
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

def parse_institutions(s,k):
    # Only explicit currency units are accepted for OTC.
    text=s.get_text(' ',strip=True)
    compact=re.sub(r'\s','',text)
    unit=1e8 if k=='taiex' else None
    for pattern,scale in [(r'單位[:：]?(?:新台幣|新臺幣)?[仟千]元',1e5),(r'單位[:：]?(?:新台幣|新臺幣)?百萬元',100),(r'單位[:：]?(?:新台幣|新臺幣)?元',1e8),(r'買進(?:金額)?[（(]元[）)]',1e8)]:
        if re.search(pattern,compact): unit=scale; break
    if unit is None: raise ValueError('OTC institution currency unit not confirmed; text='+text[:350])
    found={}
    for r in rows(s):
        if len(r)!=4: continue
        label=re.sub(r'\s','',r[0]); kind=None
        if ('外資' in label or '外國' in label) and re.search(r'不(?:含|包括).*自營',label): kind='外資'
        elif label in ('投信','投信合計','投信基金'): kind='投信'
        elif label.startswith('自營商'):
            if '避險' in label: kind='hedge'
            elif '自行' in label: kind='own'
            elif label in ('自營商','自營商合計','自營商總計'): kind='自營商'
        if kind is None: continue
        try: a,b,c=map(num,r[1:])
        except ValueError: continue
        if not (a>=0 and b>=0 and abs(a-b-c)<=1): continue
        vals=(a,b,c)
        if kind in found and found[kind]!=vals: raise ValueError('Conflicting institution rows '+kind)
        found[kind]=vals
    if '自營商' not in found and 'own' in found and 'hedge' in found:
        found['自營商']=tuple(a+b for a,b in zip(found['own'],found['hedge']))
    out={}
    for n in INSTITUTIONS:
        if n in found: out.update({n+c:v/unit for c,v in zip(['買進','賣出','買賣差額'],found[n])})
        else: print(f'[WAIT INSTITUTION ROW] {k} {n}',flush=True)
    return out

def foreign(d,k):
    if k=='taiex':
        s=soup_for('https://www.twse.com.tw/rwd/zh/fund/BFI82U',{'dayDate':d.strftime('%Y%m%d'),'type':'day','response':'html'},d)
    else:
        s=soup_for('https://www.tpex.org.tw/web/stock/3insti/3insti_summary/3itrdsum_result.php',{'l':'zh-tw','t':'D','p':'1','d':roc(d),'o':'htm'},d)
    return parse_institutions(s,k)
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
    for n in INSTITUTIONS: f[n+'累計買賣差額']=f[n+'買賣差額'].cumsum(skipna=False)
    return f

def load():
    out={k:pd.read_csv(ROOT/'data'/f'{k}.csv',index_col='日期') for k in ['taiex','otc']}
    for f in out.values():
        for c in RAW:
            if c not in f: f[c]=float('nan')
    return out

def validate(out):
    for k,f in out.items():
        if f.empty or not f.index.is_unique or not f.index.is_monotonic_increasing or f.index[0]!=BASE:
            raise ValueError(f'Invalid history dates {k}')
        for c in ['收盤指數','融資餘額']:
            if not (f[c].dropna()>0).all(): raise ValueError(f'Invalid {k} {c}')
        if f[RAW].isna().all(axis=1).any(): raise ValueError(f'Empty history row {k}')

def fill_missing(f,key,c,v):
    if pd.notna(v) and (key not in f.index or pd.isna(f.loc[key,c])):
        f.loc[key,c]=v
        return True
    return False

def parse_moneydj_short(payload):
    result=payload['ResultSet']
    if int(result['StatusCode']) != 0 or result['TAGID'].lower() != 'afterhours-market0002-2':
        raise ValueError('MoneyDJ status or market mismatch')
    balances={}
    for row in result['Result']:
        d=dateparse(row['V1']); v=num(row['V4'])
        if not (v>=0 and v.is_integer()): raise ValueError(f'Invalid short balance {d}')
        if d in balances: raise ValueError(f'Duplicate MoneyDJ date {d}')
        balances[d]=v
    if not balances: raise ValueError('Empty MoneyDJ result')
    dates=sorted(balances)
    return {d:(balances[d], balances[dates[i-1]] if i else float('nan')) for i,d in enumerate(dates)}

def moneydj_short():
    url='https://pscnetsecrwd.moneydj.com/b2brwdCommon/jsondata/3a/b1/8d/twstockdata.xdjjson'
    params={'x':'afterHours-market0002-2','b':'d','c':61,'revision':'cba958c5-ae0f-4112-a7f0-885334139610'}
    S.headers['Referer']='https://pscnetsecrwd.moneydj.com/b2brwd/page/afterHours/market/0002'
    try:
        return parse_moneydj_short(get(url,params).json())
    finally:
        S.headers.pop('Referer',None)

def update(out):
    started=time.monotonic()
    today=dt.datetime.now(ZoneInfo('Asia/Taipei')).date()
    base=dt.date.fromisoformat(BASE)
    ix={k:{} for k in out}; day={k:{} for k in out}
    dates={k:{dt.date.fromisoformat(x) for x in f.index} for k,f in out.items()}
    for k,f in out.items():
        last=max(dates[k]); month=last.replace(day=1)
        missing=f.index[f['收盤指數'].isna()]
        months={dt.date.fromisoformat(x).replace(day=1) for x in missing}
        while month<=today:
            months.add(month); month=(month.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
        for m in sorted(months):
            try: ix[k].update(indices(m,k))
            except Exception as e: print(f'[WAIT INDEX] {k} {m}: {e}',flush=True)
        dates[k].update(d for d,v in ix[k].items() if base<=d<=today and pd.notna(v) and v>0)
        print(f'[INDEX] {k} latest={max(ix[k],default=None)} today={today}',flush=True)
        if today.weekday()<5 and today not in dates[k]: print(f'[WAIT INDEX DATE] {k} {today}',flush=True)
    short={}
    f=out['otc']
    if f['融券餘額'].isna().any() or any(d.isoformat() not in f.index for d in dates['otc']):
        try: short=moneydj_short(); print(f'[MONEYDJ] {len(short)} rows',flush=True)
        except Exception as e: print(f'[WAIT MONEYDJ] {e}',flush=True)
    for k,f in out.items():
        months={d.replace(day=1) for d in dates[k] if d.isoformat() not in f.index or f.loc[d.isoformat(),RAW[6:8]].isna().any()}
        for m in sorted(months):
            try: day[k].update(daytrade_month(m,k))
            except Exception as e: print(f'[WAIT DAYTRADE] {k} {m}: {e}',flush=True)
    skipped=0; filled=0
    for k,f in out.items():
        for d in sorted(dates[k]):
            key=d.isoformat(); before=filled
            if d in ix[k] and pd.notna(ix[k][d]) and ix[k][d]>0:
                filled+=fill_missing(f,key,'收盤指數',ix[k][d])
            if key not in f.index: continue
            need_margin=pd.isna(f.loc[key,'融資餘額']); need_short=pd.isna(f.loc[key,'融券餘額'])
            core={}
            if need_margin or (need_short and (k!='otc' or d not in short)):
                try: core=credit(d,k)
                except Exception as e: print(f'[WAIT CREDIT] {k} {d}: {e}',flush=True)
            if k=='otc' and need_short and d in short: core['融券餘額']=short[d]
            for c,(current,previous) in core.items():
                filled+=fill_missing(f,key,c,current)
                if key==BASE and previous>0:
                    name='融資' if c=='融資餘額' else '融券'
                    for suffix,v in [('日變動',current-previous),('日%',(current/previous-1)*100)]:
                        if name+suffix in f.columns: fill_missing(f,key,name+suffix,v)
            if f.loc[key,INST].isna().any():
                try:
                    for c,v in foreign(d,k).items(): filled+=fill_missing(f,key,c,v)
                except Exception as e: print(f'[WAIT FOREIGN] {k} {d}: {e}',flush=True)
            if d in day[k]:
                for c,v in zip(RAW[6:8],day[k][d]): filled+=fill_missing(f,key,c,v)
            if filled==before: skipped+=1
            pending=[c for c in RAW if pd.isna(f.loc[key,c])]
            if pending: print(f'[PENDING] {k} {d}: {pending}',flush=True)
            print(f'[DAY] {k} {d} filled={filled-before}',flush=True)
        out[k]=f.sort_index()
    for k,f in out.items():
        for c in RAW: print(f'[COVERAGE] {k} {c}: {f[c].notna().sum()}/{len(f)} latest={f[c].last_valid_index()}',flush=True)
    print(f'[SUMMARY] filled={filled} unchanged_days={skipped} elapsed={time.monotonic()-started:.1f}s',flush=True)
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

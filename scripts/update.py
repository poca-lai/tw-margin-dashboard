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
            for pat,scale in [(r'單位\s*[:：]?\s*[仟千]元',1e5),(r'單位\s*[:：]?\s*百萬元',100),(r'單位\s*[:：]?\s*元',1e8)]:
                if re.search(pat,text): unit=scale; break

from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

def build(out):
    panels=[]
    for j,(k,d) in enumerate(out.items()):
        m,mid=('上市','tw') if k=='taiex' else ('上櫃','ot'); d=d.reset_index(); cols=list(d.columns[1:]); hover=['<br>'.join(f'{c}: {v:,.2f}' if pd.notna(v) else f'{c}: —' for c,v in r.items() if c!='日期') for _,r in d.iterrows()]; charts=[]
        for n,(title,keys,line) in enumerate([('累計變動（%）',['指數累計%','融資累計%'],True),('每日融資增減（億元）',['融資日變動'],False),('每日變動率（%）',['指數日%','融資日%'],False)]):
            fig=go.Figure()
            for c in keys:
                cls=go.Scatter if line else go.Bar; fig.add_trace(cls(x=d['日期'],y=d[c],name=c,text=hover,hovertemplate='%{x}<br>%{text}<extra></extra>',**({'mode':'lines+markers'} if line else {})))
            fig.update_layout(title=title,template='plotly_white',height=370,barmode='group',xaxis={'type':'category','nticks':12},margin={'l':60,'r':20,'t':55,'b':55});charts.append(pio.to_html(fig,full_html=False,include_plotlyjs=(j==0 and n==0)))
        low=d['收盤指數'].idxmin();high=d.loc[low:,'收盤指數'].idxmax();pts=sorted(set([0,low,high,len(d)-1]));rows=[]
        for a,b in zip(pts,pts[1:]):
            x,y=d.iloc[a],d.iloc[b];ip=(y['收盤指數']/x['收盤指數']-1)*100;mp=(y['融資餘額']/x['融資餘額']-1)*100;rows.append([x['日期'],y['日期'],x['收盤指數'],y['收盤指數'],x['融資餘額'],y['融資餘額'],ip,mp,mp-ip])
        wave=pd.DataFrame(rows,columns=['起日','迄日','起指數','迄指數','起融資','迄融資','指數%','融資%','背離pp']).to_html(index=False,float_format=lambda x:f'{x:,.2f}')
        daily=d.to_html(index=False,float_format=lambda x:f'{x:,.2f}',na_rep='—');panels.append(f'<section class="market" id="{mid}"><h2>{m}｜{len(d)}交易日</h2><div class="view" data-panel="charts">'+''.join(charts)+f'</div><div class="view" data-panel="waves" hidden><p>全期最低收盤及其後最高收盤為轉折</p>{wave}</div><div class="view" data-panel="daily" hidden>{daily}</div></section>')
    status=f'固定基準 2026/10/06｜資料截至 {out["taiex"].index[-1]}｜歷史種子來自原始影片、JSON及補值，未全數獨立核實；新資料採 TWSE / TPEx 官方報表。首日融資日變動未取得。'
    return Path(__file__).with_name('template.html').read_text().replace('{{STATUS}}',status).replace('{{PANELS}}',''.join(panels))

from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

def build(out):
    panels=[]; first=True
    for k,f in out.items():
        m,mid=('上市','tw') if k=='taiex' else ('上櫃','ot'); d=f.reset_index(); r=d.iloc[-1]
        hover=['<br>'.join(f'{c}: {v:,.2f}' if pd.notna(v) else f'{c}: —' for c,v in row.items() if c!='日期') for _,row in d.iterrows()]
        def chart(title, keys, line=False, dual=False):
            nonlocal first

            fig = make_subplots(
                specs=[[{'secondary_y': True}]]
            ) if dual else go.Figure()

            for i, c in enumerate(keys):
                opts = dict(
                    x=d['日期'],
                    y=d[c],
                    name=c,
                    hovertext=hover,
                    hoverinfo='all',
                    hovertemplate='%{fullData.name}: %{y:,.2f}<br>%{hovertext}<extra></extra>' if len(keys)==1 else '%{fullData.name}: %{y:,.2f}<extra></extra>'
                )

                if line:
                    trace = go.Scatter(
                        **opts,
                        mode='lines+markers',
                        connectgaps=False
                    )
                else:
                    trace = go.Bar(
                        **opts,
                        textposition='none',
                        marker_color=[
                            '#d9363e' if v >= 0 else '#16834b'
                            for v in d[c]
                        ] if len(keys) == 1 else None
                    )

                if dual:
                    fig.add_trace(trace, secondary_y=i == 1)
                else:
                    fig.add_trace(trace)

            if dual:
                fig.update_yaxes(
                    title_text='億元',
                    secondary_y=False
                )
                fig.update_yaxes(
                    title_text='%',
                    secondary_y=True
                )

            fig.update_layout(
                title=title,
                template='plotly_white',
                height=370,
                barmode='group',
                hovermode='x unified',
                hoverdistance=-1,
                spikedistance=-1,
                xaxis={
                    'type': 'category',
                    'nticks': 12
                },
                margin={
                    'l': 60,
                    'r': 55,
                    't': 55,
                    'b': 55
                }
            )

            html = pio.to_html(
                fig,
                full_html=False,
                include_plotlyjs=first,
                config={
                    'responsive': True,
                    'displaylogo': False,
                    'staticPlot': False
                }
            )

            first = False
            return html
        def fmt(c,unit=''):
            v=r[c]; return '—' if pd.isna(v) else f'{v:,.0f}{unit}' if unit=='張' else f'{v:,.2f}{unit}'
        metrics=[('收盤指數','收盤指數','點'),('指數日漲跌','指數日%','%'),('融資餘額','融資餘額','億元'),('融資日增減','融資日變動','億元'),('融券餘額','融券餘額','張'),('融券日增減','融券日變動','張'),('外資買賣差額','外資買賣差額','億元'),('外資累計買賣差額','外資累計買賣差額','億元')]
        for n in ['投信','自營商']:
            metrics.extend([(n+'買賣差額',n+'買賣差額','億元'),(n+'累計買賣差額',n+'累計買賣差額','億元')])
        coverage='<p>各欄位最新有效日期（未公布不補零）：</p>'+pd.DataFrame([(c,f[c].last_valid_index() or '—') for c in ['收盤指數','融資餘額','融券餘額','外資買賣差額','投信買賣差額','自營商買賣差額','當沖買進比重','當沖賣出比重']],columns=['項目','最新日期']).to_html(index=False)
        overview='<div class="summary-grid">'+''.join(f'<div class="metric"><div class="metric-label">{label}</div><div class="metric-value">{fmt(c,u)}</div></div>' for label,c,u in metrics)+'</div>'
        overview+=f'<div class="daytrade-box">當日沖銷比例（買進 ～ 賣出）<div class="daytrade-value">{fmt("當沖買進比重","%")} ～ {fmt("當沖賣出比重","%")}</div>當日沖銷交易總買進成交金額占市場比重 ～ 當日沖銷交易總賣出成交金額占市場比重</div>'
        views={'overview':overview+coverage}
        for name,panel,unit in [('融資','charts','億元'),('融券','short','張')]:
            views[panel]=chart(f'指數與{name}累計變動（%）',['指數累計%',name+'累計%'],True)+chart(f'每日{name}增減（{unit}）',[name+'日變動'])+chart(f'每日指數與{name}變動率（%）',['指數日%',name+'日%'])
        names=['外資','投信','自營商']
        views['foreign']=chart('三大法人每日買賣差額（億元）',[n+'買賣差額' for n in names])+chart('三大法人累計買賣差額（億元）',[n+'累計買賣差額' for n in names],True)
        for n in names:
            views['foreign']+=chart(f'每日{n}買賣差額（億元）',[n+'買賣差額'])+chart(f'{n}累計買賣差額與指數',[n+'累計買賣差額','指數累計%'],True,True)
        views['daytrade']=chart('每日當沖買進與賣出成交金額占比（%）',['當沖買進比重','當沖賣出比重'],True)
        low=d['收盤指數'].idxmin(); high=d.loc[low:,'收盤指數'].idxmax(); pts=sorted(set([0,low,high,len(d)-1])); waves=[]
        for name in ['融資','融券']:
            rows=[]
            for a,b in zip(pts,pts[1:]):
                x,y=d.iloc[a],d.iloc[b]; c=name+'餘額'; ip=(y['收盤指數']/x['收盤指數']-1)*100; mp=(y[c]/x[c]-1)*100 if x[c]!=0 else float('nan'); rows.append([x['日期'],y['日期'],x['收盤指數'],y['收盤指數'],x[c],y[c],ip,mp,mp-ip])
            waves.append(f'<h3>{name}波段比較</h3>'+pd.DataFrame(rows,columns=['起日','迄日','起指數','迄指數','起'+name,'迄'+name,'指數%',name+'%','背離pp']).to_html(index=False,float_format=lambda x:f'{x:,.2f}',na_rep='—'))
        views['waves']='<p>沿用原版：全期最低收盤及其後最高收盤為轉折。</p>'+''.join(waves)
        views['daily']=d.to_html(index=False,float_format=lambda x:f'{x:,.2f}',na_rep='—')
        panels.append(
            f'<section class="market" id="{mid}">'
            f'<h2>{m}｜{len(d)}交易日｜{r["日期"]}</h2>'
            + ''.join(
                f'<div class="view" data-panel="{key}"'
                + (' hidden' if key != 'overview' else '')
                + '>' + val + '</div>'
                for key, val in views.items()
            )
            + '</section>'
        )

    status = (
        f'固定基準 2026/10/06｜'
        f'上市截至 {out["taiex"].index[-1]}｜上櫃截至 {out["otc"].index[-1]}｜'
        '上市與上櫃分開統計｜'
        '缺漏資料以 — 表示'
    )

    return (
        Path(__file__)
        .with_name('template.html')
        .read_text(encoding='utf-8')
        .replace('{{STATUS}}', status)
        .replace('{{PANELS}}', ''.join(panels))
    )

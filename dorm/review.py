"""候选结果的阅读辅助，不改变优化或默认选择策略。"""
import pandas as pd

def axis_domain(values):
    lo=min(values);hi=max(values);pad=max((hi-lo)*.18,.015)
    return [max(0.,lo-pad),min(100.,hi+pad)]

def candidate_chart(candidates):
    import altair as alt
    # 完全重合的点合并标签，避免伪造位置抖动而改变实际分值。
    groups={}
    for item in candidates:
        metrics=item['evaluation']['metrics'];key=(metrics['平均满意度'],metrics['最低满意度'])
        groups.setdefault(key,[]).append(item['label'])
    df=pd.DataFrame([{'方案':' / '.join(labels),'平均满意度':x,'最低满意度':y} for (x,y),labels in groups.items()])
    base=alt.Chart(df).encode(x=alt.X('平均满意度:Q',scale=alt.Scale(domain=axis_domain(df['平均满意度']),zero=False,nice=False),axis=alt.Axis(format='.3f')),
                              y=alt.Y('最低满意度:Q',scale=alt.Scale(domain=axis_domain(df['最低满意度']),zero=False,nice=False),axis=alt.Axis(format='.3f')),
                              tooltip=[alt.Tooltip('方案:N'),alt.Tooltip('平均满意度:Q',format='.4f'),alt.Tooltip('最低满意度:Q',format='.4f')])
    points=base.mark_point(size=150,filled=True).encode(color=alt.Color('方案:N',legend=None))
    labels=base.mark_text(dy=-14,fontSize=11).encode(text='方案:N')
    return (points+labels).properties(height=420).interactive()

def tradeoffs(candidates):
    ordered=sorted(candidates,key=lambda c:c['evaluation']['metrics']['平均满意度']);rows=[]
    for first,second in zip(ordered,ordered[1:]):
        a=first['evaluation']['metrics'];b=second['evaluation']['metrics']
        gain=b['平均满意度']-a['平均满意度'];change=b['最低满意度']-a['最低满意度']
        interpretation='平均与最低满意度同时提高' if change>1e-7 else ('最低满意度基本不变' if abs(change)<=1e-7 else '提高平均满意度，需要让最低满意度下降')
        ratio=-change/gain if gain>=.01 and change< -1e-7 else None
        if 0<gain<.01: interpretation+='；平均变化不足0.01分，不计算比值'
        rows.append({'从':first['label'],'到':second['label'],'平均满意度变化':gain,'最低满意度变化':change,'每提高1分平均所需底线让步':ratio,'说明':interpretation})
    return pd.DataFrame(rows)

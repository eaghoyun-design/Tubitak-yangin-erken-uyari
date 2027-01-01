"""V38: bağımsız kontrol ve harita için ortak çok sınıflı yüzey yangını hesabı."""
from pathlib import Path
import json
import math as m
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import pyrothermel as pyro
from m4 import xy, ornekler, polar, puan

MODELS = {1:"Kısa ot",2:"Ağaç altında ot",3:"Uzun ot",4:"Maki / Sık Çalı",
          5:"Seyrek çalı",8:"Sıkışık döküntü",9:"Gevşek yaprak döküntüsü",10:"Orman altı örtüsü"}
REFERENCE = [27.37,10.96,34.45,24.12,4.89,0.59,2.56,2.66]


@st.cache_data(show_spinner=False,max_entries=256)
def ros(k=4,w=20.,d=.08,g=.1,l=1.):
    """w: 10 m'de km/sa, d,l: kuru ağırlık oranı, g: yükselme/yatay mesafe."""
    if k not in MODELS or not all(m.isfinite(x) for x in (w,d,g,l)) or min(w,d,g,l)<0:
        raise ValueError("Geçersiz yakıt veya meteoroloji girdisi.")
    run=pyro.PyrothermelRun(pyro.FuelModel.from_existing(int(k)),
        pyro.MoistureScenario(d,d,d,l,l),float(w*.4),slope=m.degrees(m.atan(g)))
    value=run.run_surface_fire_in_direction_of_max_spread()['spread_rate']*1000/60
    if not m.isfinite(value) or value<0:
        raise ValueError("Geçersiz yayılma hızı.")
    return value


def roads(speed,wait,grade):
    center=(36.8844,31.3534)
    step=2.5/111.32/m.sqrt(2)
    origin=(center[0]+step,center[1]-step/m.cos(m.radians(center[0])))
    e=m.sqrt(1-1/3.4**2)
    data=json.loads(Path(__file__).with_name("manavgat_v38.json").read_text(encoding="utf8"))
    rows=[]
    for item in data:
        pts=item['pts']
        points=[xy(origin,(y,x)) for x,y in pts]
        a=abs((polar(*center,*pts[-1][::-1])[1]-polar(*origin,*center)[1]+180)%360-180)
        s=np.array(item['s'])
        L=s[-1]
        ds=np.diff(s)
        slopes=np.diff(item['z'])/ds
        v=75*np.exp(-3.5*(abs(slopes+.05)-.05)) if grade else 75
        time=np.r_[0,np.cumsum(ds/v)]
        def margin(n):
            return min((m.hypot(x,y)-e*(x-y)/m.sqrt(2))/(speed*(1-e))
                       -np.interp(f*L,s,time) for f,x,y in ornekler(points,n))-wait
        first,last=margin(12),margin(241)
        rows.append([item['id'],L,time[-1],first,last,puan(L,first,a)])
    df=pd.DataFrame(rows,columns=['Yol','Metre','Yürüyüş (dk)','12 nokta (dk)','241 nokta (dk)','M4 puanı'])
    valid=df[(df['12 nokta (dk)']>0)&(df['241 nokta (dk)']>0)]
    best=int(valid.loc[valid['M4 puanı'].idxmin(),'Yol']) if len(valid) else None
    return df,best,data,center


def report_page():
    st.subheader("V38 · Yakıt ve yol kontrolü")
    st.caption("Hesaplar açılışta yapılır. Bu bölümde harita veya hava servisine bağlanılmaz.")
    values=[ros(k) for k in MODELS]
    speed=ros(4,25.,.078,0.)
    c1,c2=st.columns(2)
    c1.metric("Standart test · Sık çalı",f"{values[3]:.2f} m/dk")
    c2.metric("Manavgat · Sık çalı",f"{speed:.2f} m/dk")
    if [round(x,2) for x in values]!=REFERENCE or round(speed,2)!=32.28:
        st.error("Hızlar V38 ile uyuşmuyor. Bağımlılıkları kontrol edin.")
        return
    st.success("8 yakıt modeli ve Manavgat hızı V38 ile uyumlu.")
    with st.expander("Tablo 8 · Sekiz modelin hesabı"):
        st.write("Rüzgâr 20 km/sa, alev düzeyinde 8 km/sa, eğim %10, ölü nemi %8 ve canlı nemi %100.")
        st.dataframe(pd.DataFrame({'Model':list(MODELS),'Örtü':list(MODELS.values()),
            'Hesap (m/dk)':np.round(values,2),'Rapor (m/dk)':REFERENCE}),hide_index=True)
    st.subheader("Manavgat · Kayıtlı dört yol")
    st.caption("Model 4 · Ölü nemi %7,8 · Canlı nemi %100 · Yangın eğimi %0 · Rüzgâr 25 km/sa, 315°’den · Odak 2,5 km kuzeybatıda")
    st.caption("Bu ayarlar rapordaki tatbikat içindir. Hedefler resmî toplanma alanı değildir.")
    grade=st.radio("Yürüyüş",["Sabit 75 m/dk","Yol eğimine göre"],horizontal=True)
    wait=st.slider("Çıkış gecikmesi (dk)",0,20,0,5)
    df,best,data,center=roads(speed,wait,grade.startswith("Yol"))
    if best is None:
        st.warning("Her iki kontrolde pozitif fark veren yol bulunamadı.")
    else:
        val=df.loc[df.Yol==best,'241 nokta (dk)'].iloc[0]
        st.metric(f"M4 ikinci kontrol · Yol {best}",f"{val:+.2f} dk")
    st.caption("Fark = yangının varış süresi − yayanın varış süresi. Pozitif sonuç güvenlik garantisi vermez.")
    st.dataframe(df.round(3),hide_index=True)
    fig=go.Figure()
    for item in data:
        x,y=np.array(item['pts']).T
        fig.add_scatter(x=(x-center[1])*89,y=(y-center[0])*111.32,
            name=f"Yol {item['id']}",mode="lines",line=dict(width=5 if item['id']==best else 2,
            color=["#277981","#bf673b","#7150af","#4771ae"][item['id']-1]))
    fig.add_scatter(x=[0],y=[0],mode="markers",name="Başlangıç",marker_color="#999999")
    fig.update_layout(height=380,xaxis_title="Doğu (km)",yaxis_title="Kuzey (km)",yaxis_scaleanchor="x")
    st.plotly_chart(fig)
    st.caption("Kayıtlı yol geometrisi © OpenStreetMap katkıcıları · OSRM · Yükselti Open-Meteo / Copernicus DEM")
    df['Gecikme (dk)']=wait
    df['Yürüyüş modeli']=grade
    df['Seçim']=df.Yol==best
    st.download_button("Deneyi CSV olarak indir",df.to_csv(index=False,sep=";",decimal=",").encode("utf-8-sig"),
                       "Manavgat_V38.csv","text/csv")

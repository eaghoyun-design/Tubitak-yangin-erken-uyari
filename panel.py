import streamlit as st
import json, math, time, html, requests, folium
from pathlib import Path
import plotly.graph_objects as go
from streamlit_folium import st_folium
from m4 import polar,senaryo,degerlendir,sec,ikinci_kontrol

def tablo(rows,model,no=None):
    best=sec(rows,model)
    if best is None:
        st.warning("Puanlanabilecek yol yok.")
        return
    st.caption("M3 mesafe ve yönü, M4 yol boyunca kalan süreyi de kullanır. M5 ilk kontrolde kesişmeyen en kısa yolu seçer. Böyle bir yol yoksa en büyük zaman farkını alır.")
    for c,m in zip(st.columns(3),['M3','M4','M5']):
        r=sec(rows,m)
        c.metric(m+' · '+r['ad'],f"{r['ince']:+.2f} dk")
        c.caption(f"{r['metre']:.0f} m · 241 nokta")
    ilk=best
    if model=="M4":
        best=ikinci_kontrol(rows)
        if best is None:
            st.warning("Her iki kontrolde de pozitif süre farkı veren yol yok. Hiçbir yol seçilmedi.")
        elif best is not ilk:
            st.warning(f"İlk M4 seçimi · {ilk['ad']} · Kesişim görüldü. İlk sonuç deney kaydında korunuyor.")
            st.info(f"İkinci kontrol · {best['ad']} · {best['ince']:+.2f} dk · Örneklenen noktalarda kesişim görülmedi.")
        else:
            st.info(f"İkinci kontrol · {best['ad']} · İlk seçim değişmedi. Örneklenen noktalarda kesişim görülmedi.")
        st.caption("İkinci kontrol, iki ölçümde de farkı pozitif olanlar arasından en düşük ilk M4 puanını seçer. Bu işlem yalnızca tatbikat içindir, güvenliği garanti etmez.")
        if no is not None:
            st.caption("Deneyde sonradan değişen koşullar burada biliniyor. İkinci kontrol geriye dönük bir incelemedir ve ilk deneyin başarı oranlarına dahil edilmez.")
    elif best['ince']<=0 or best['d']<=0:
        st.warning(f"{model} seçimi en az bir kontrolde kesişti. Haritada öne çıkarılmadı.")
        best=None
    else:
        st.info("Örneklenen noktalarda kesişim görülmedi. Bu bir güvenlik garantisi değildir.")
    st.caption("Fark = yangının varış zamanı − yayanın varış zamanı. Eksi değer, yangının o noktaya daha önce ulaştığını gösterir. Sıfır da kesişim sayılır.")
    data=[{'Aday':r['ad'],'Yol (m)':round(r['metre'],1),'12 nokta (dk)':round(r['d'],3),
           '241 nokta (dk)':round(r['ince'],3),'M4 puanı':round(r['m4'],2),
           'Kontrol':'Kesişim' if r['ince']<=0 else 'Kesişim görülmedi'} for r in sorted(rows,key=lambda v:v['m4'])]
    for item in data:
        item['İlk seçim '+model]='Evet' if item['Aday']==ilk['ad'] else ''
        if model=='M4':
            item['İkinci seçim']='Evet' if best and item['Aday']==best['ad'] else ''
    # Sabit hedef modu: istenen ve gerçek yol ucu ayrı kaydedilir.
    if rows and all("hedef_sapma" in r for r in rows):
        by_name={r["ad"]:r for r in rows}
        for item in data:
            r=by_name[item["Aday"]]
            item.update({"İstenen enlem":round(r["istenen_lat"],6),
                         "İstenen boylam":round(r["istenen_lon"],6),
                         "Yol ucu enlem":round(r["lat"],6),
                         "Yol ucu boylam":round(r["lon"],6),
                         "Hedef sapması (m)":round(r["hedef_sapma"],1)})
    st.dataframe(data,hide_index=True)
    import pandas as pd
    st.download_button("Karşılaştırmayı indir",pd.DataFrame(data).to_csv(index=False,sep=";",decimal=",").encode("utf-8-sig"),f"Deney_{no}_kontrol.csv" if no else f"Harita_{model}.csv","text/csv")
    return best

def demo():
    st.subheader("M4 · İki deneyin tekrarı")
    no=st.radio("Deney numarası",[61,31],horizontal=True)
    rows=[senaryo(r) for r in json.loads(Path(__file__).with_name('ornekler.json').read_text()) if r['id']==no]
    st.write("Sekiz sanal yolun ilk seçimi 12 noktada yapılıyor. Sonra yön, hızlar ve bekleme değişiyor. Aşağıdaki süreler değişimden sonraki en küçük farklar.")
    ikinci=tablo(rows,'M4',no)
    fig=go.Figure()
    for r in rows:
        x,y=zip(*r['pts'])
        label=next((m for m in ('M4','M5') if sec(rows,m)==r),None)
        if r is ikinci:
            label=(label+' + ' if label else '')+'İkinci kontrol'
        fig.add_scatter(x=x,y=y,mode="lines+markers",name=r['ad']+(' · '+label if label else ''),line=dict(color='#8038bc' if r is ikinci else {'M4':'#187c85','M5':'#db8524'}.get(label,'#b6bfcd'),width=4 if label else 1))
    fig.add_scatter(x=[0],y=[0],name="Yangın odağı",mode="markers",marker=dict(color="red",size=12))
    fig.update_layout(xaxis_title="Doğu (m)",yaxis_title="Kuzey (m)",yaxis_scaleanchor="x",height=400)
    st.plotly_chart(fig)
    st.caption("Veri kaynağı: adaylar.csv (ilk 500 deney). Puanlar ve zaman farkları açılışta yeniden hesaplanır. Harita modu gerçek yol geometrisi kullanır ve bu deneylerden farklıdır.")

@st.cache_data(ttl=300,show_spinner=False)
def rota(bas,hedef,araba,hedef_sinir=60):
    profil="car/route/v1/driving" if araba else "foot/route/v1/foot"
    url=f"https://routing.openstreetmap.de/routed-{profil}/{bas[1]},{bas[0]};{hedef[1]},{hedef[0]}"
    try:
        resp=requests.get(url,params=dict(overview='full',geometries='geojson'),timeout=10,headers={'User-Agent':'YanginTatbikat/1.0'})
        resp.raise_for_status()
        r=resp.json()['routes'][0]
        pts=[(float(y),float(x)) for x,y in r['geometry']['coordinates']]
        L=float(r['distance'])
        if len(pts)<2 or not 0<L<100000 or any(not(-90<=y<=90 and -180<=x<=180) for y,x in pts):return None
        if polar(*bas,*pts[0])[0]>60 or polar(*hedef,*pts[-1])[0]>hedef_sinir:return None
        if sum(polar(*a,*b)[0] for a,b in zip(pts,pts[1:]))<1:return None
        return dict(pts=pts,metre=L)
    except (requests.RequestException,ValueError,KeyError,IndexError,TypeError):
        return None

def sabit_hedefler(bas):
    """Koşullardan bağımsız beş geometrik eğitim noktası; yol veya güvenli alan değildir."""
    lat, lon = bas
    adaylar = []
    for i, (mesafe, derece) in enumerate(((650, 0), (650, 90), (750, 180), (750, 270), (950, 135)), 1):
        a = math.radians(derece)
        y = lat + mesafe*math.cos(a)/111320
        x = lon + mesafe*math.sin(a)/(111320*max(math.cos(math.radians(lat)), .1))
        adaylar.append(dict(ad=f"Deneme {i}", lat=y, lon=x))
    return adaylar

def harita(bas,odak,hiz,yon,araba,aday_getir):
    st.subheader("Yol karşılaştırması")
    st.caption("Eğitim modeli · OSM parkları ve toplanma noktaları resmî olarak doğrulanmadı. Başlangıç ve hedef koordinatları yol sorgusu için Overpass ve OSRM servislerine gönderilir.")
    model='M3' if araba else st.radio("Haritada göster",['M4','M3','M5'],horizontal=True)
    if araba:st.info("Araç modunda yalnızca M3 sıralaması gösterilir. M4 ve M5 yaya deneyleridir.")
    else:
        st.caption("Rapordaki deneylerle aynı puanlama ve 3,4 elips oranı. Haritada yayılma yönü rüzgârın gittiği yöndür. Deneyden farklı olarak OSRM yolunu kullanırız. 241 nokta burada aynı hava koşullarında kontrol edilir.")
    bek=st.sidebar.slider("Çıkış gecikmesi (dk)",0,20,0) if not araba else 0
    yaya=st.sidebar.slider("Yürüme hızı (m/dk)",30,120,75,5) if not araba else 75
    kaynaklar=["Sabit 5 eğitim hedefi (OSRM)", "OSM adaylarını ara"] if not araba else ["OSM adaylarını ara"]
    if bas==(41.0973,28.7961):
        kaynaklar.insert(0,"Başakşehir • 3 örnek hedef")
    kaynak=st.radio("Hedef kaynağı",kaynaklar,horizontal=True)
    if kaynak.startswith("Başakşehir"):
        st.caption("Üç deneme koordinatı yalnızca yol geometrisini karşılaştırmak içindir. Toplanma alanı değildir. Yol verisi OSRM üzerinden gelir.")
    sabit = kaynak.startswith("Sabit 5")
    if sabit:
        st.caption("Beş hedef önceden belirlenen yön ve uzaklıklardan üretilir. Bunlar park, toplanma alanı veya tahliye önerisi değildir. OSRM'nin verdiği gerçek yol uçları kullanılır. Başlangıçta en çok 60 m, hedefte en çok 200 m sapmaya izin verilir; sapma CSV'de kaydedilir. Koşullar değişince hedefleri yeniden getirmek gerekmez.")
    key=(bas,araba,kaynak)
    if st.button("Aday yolları getir",type="primary"):
        st.session_state.pop('yollar',None)
        with st.spinner("Harita verileri alınıyor…"):
            if kaynak.startswith("Başakşehir"):
                adaylar=[dict(ad="Örnek "+str(i+1),lat=y,lon=x) for i,(y,x) in enumerate([(41.102,28.79),(41.102,28.80),(41.095,28.79)])]
            elif sabit:
                adaylar=sabit_hedefler(bas)
            else:
                try:
                    adaylar=aday_getir(*bas,0.)
                except RuntimeError as exc:
                    st.warning(str(exc))
                    adaylar=[]
            records=[]
            for i,r in enumerate(sorted(adaylar,key=lambda r:polar(*bas,r['lat'],r['lon'])[0])[:5]):
                if i:time.sleep(1.1)
                hedef=(r['lat'],r['lon'])
                geo=rota(bas,hedef,araba,200 if sabit else 60)
                if geo:
                    kayit=dict(r,**geo,ad=r['ad'] if sabit else f"{i+1} · "+r['ad'])
                    if sabit:
                        y,x=geo['pts'][-1]
                        kayit.update(lat=y,lon=x,hedef_sapma=polar(*hedef,y,x)[0],
                                     istenen_lat=hedef[0],istenen_lon=hedef[1])
                    records.append(kayit)
            st.session_state.yollar=(key,records,min(len(adaylar),5))
    m=folium.Map(location=bas,zoom_start=13)
    folium.Marker(bas,tooltip="Başlangıç").add_to(m)
    folium.Marker(odak,tooltip="Model odağı",icon=folium.Icon(color="red",icon="fire")).add_to(m)
    bounds=[bas,odak]
    saved=st.session_state.get('yollar')
    if saved and saved[0]==key:
        _,routes,total=saved
        st.caption(f"İncelenen {total} adaydan {len(routes)} yol kullanılabildi. Başlangıç sapma sınırı 60 m, hedef sapma sınırı {200 if sabit else 60} m.")
        if not total:
            st.warning("Aday listesi boş. Sabit eğitim hedeflerini deneyebilir veya OSM sorgusunu yeniden yapabilirsiniz.")
        best=None
        if not routes:
            st.warning("Aday veya geçerli yol alınamadı. Düz çizgiyle rota üretilmedi. Başka bir konum ya da örnek deney seçin.")
        elif araba:
            def skor(r):
                h=(r['lat'],r['lon'])
                d,a=polar(*bas,*h)
                return d+25*abs((a-polar(*odak,*bas)[1]+180)%360-180)+4500*(polar(*odak,*h)[0]<d)
            best=min(routes,key=skor)
            st.write("M3 ·",best['ad'],round(best['metre']),"m")
        elif not math.isfinite(hiz) or hiz<=0.001:
            st.warning("Model hızı sıfır veya geçersiz. Yol puanlaması yapılmadı. Tatbikatta yakıt ve nemi kontrol edin.")
        else:
            rows=degerlendir(routes,odak,bas,hiz,yon,bek,yaya)
            if len(rows)==1:st.warning("Tek yol var. Yöntemler arasında anlamlı bir karşılaştırma yapılamaz.")
            best=tablo(rows,model)
            if best: st.caption(f"İncelenen yol: {best['ad']} · Hareket süresi {best['metre']/yaya:.1f} dk + {bek} dk bekleme. Mor çizgi yalnızca model seçimini gösterir.")
        for r in sorted(routes,key=lambda v:v['ad']==(best or {}).get('ad')):
            active=best and r['ad']==best['ad']
            bounds.extend(r['pts'])
            name=html.escape(r['ad'])
            folium.PolyLine(r['pts'],color='#8038bc' if active else '#637384',weight=6 if active else 3,tooltip=name).add_to(m)
            folium.CircleMarker(r['pts'][-1],radius=6,tooltip=name,fill=True).add_to(m)
    m.fit_bounds(bounds,padding=(30,30),max_zoom=16)
    st_folium(m,height=460,returned_objects=[],use_container_width=True)

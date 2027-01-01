import streamlit as st
import folium
import requests
import math
import plotly.graph_objects as go
from streamlit_folium import st_folium
from streamlit_js_eval import get_geolocation
from api_servisi import (
    canli_hava_durumu_cek, 
    nasa_aktif_yangin_tara
)
from varis import mesafe_ve_aci_hesapla
from yakit_v38 import MODELS, ros, report_page

from panel import demo,harita
st.title("Orman yangını · Yol ve zaman deneyi")
st.warning("Eğitim ve tatbikat içindir. Gerçek bir yangında bu modeli yol tarifi veya tahliye kararı için kullanmayın.")
area = st.sidebar.radio("Çalışma alanı", ["V38 • Rapor kontrolü", "Örnek deneyler", "Harita ve tatbikat"])
if area == "V38 • Rapor kontrolü":
    report_page()
    st.stop()
if area == "Örnek deneyler":
    st.caption("V38 • Sanal deneyler sabit senaryo hızlarını kullanır. Yakıt hesabı için Rapor kontrolü bölümünü açın.")
    demo()
    st.stop()
if "kullanici_lat" not in st.session_state: st.session_state.kullanici_lat = 41.0973 
if "kullanici_lon" not in st.session_state: st.session_state.kullanici_lon = 28.7961
if "secili_adres" not in st.session_state: st.session_state.secili_adres = "Başakşehir, İstanbul"
if "son_aramalar" not in st.session_state: st.session_state.son_aramalar = []

# ==============================================================================
# YARDIMCI FONKSİYONLAR VE ÖNBELLEK
# ==============================================================================
def yon_metne_cevir(derece):
    yonler = ["Kuzey", "Kuzeydoğu", "Doğu", "Güneydoğu", "Güney", "Güneybatı", "Batı", "Kuzeybatı", "Kuzey"]
    idx = int(round(derece / 45)) % 8
    return yonler[idx]

def aci_farki_derece(a1, a2):
    return abs((a1 - a2 + 180.0) % 360.0 - 180.0)

def hedef_nokta_hesapla(lat, lon, mesafe_km, aci_deg):
    yeni_lat = lat + (mesafe_km * math.cos(math.radians(aci_deg))) / 111.32
    cos_lat = max(math.cos(math.radians(lat)), 0.1)
    yeni_lon = lon + (mesafe_km * math.sin(math.radians(aci_deg))) / (111.32 * cos_lat)
    return yeni_lat, yeni_lon

@st.cache_data(ttl=1800)
def konum_onerileri_getir(sorgu):
    oneriler = []
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": sorgu,
            "format": "json",
            "addressdetails": 1,
            "countrycodes": "tr",
            "limit": 6,
            "accept-language": "tr"
        }
        headers = {"User-Agent": "Tubitak2204A_YanginErkenUyari/1.0"}
        resp = requests.get(url, params=params, headers=headers, timeout=6)
        if resp.status_code == 200:
            for item in resp.json():
                tam_ad = item.get("display_name", "")
                parcalar = [p.strip() for p in tam_ad.split(",") if p.strip()]
                ana_ad = parcalar[0] if parcalar else sorgu
                alt_detay = ", ".join(parcalar[1:4]) if len(parcalar) > 1 else ""
                if len(alt_detay) > 38:
                    alt_detay = alt_detay[:35] + "..."
                oneriler.append({
                    "ana_ad": ana_ad,
                    "alt_detay": alt_detay,
                    "tam_ad": f"{ana_ad} ({alt_detay})" if alt_detay else ana_ad,
                    "lat": float(item["lat"]),
                    "lon": float(item["lon"])
                })
    except Exception:
        pass
    return oneriler

@st.cache_data(ttl=300, show_spinner=False)
def nokta_adaylari_getir(lat, lon, guvenli_aci):
    # Hata ile başarılı ancak boş sorguyu birbirinden ayır. Hataları önbelleğe alma.
    filtre = "".join(
        f'{tip}["{anahtar}"="{deger}"](around:{cap},{lat},{lon});'
        for anahtar, deger, cap in (
            ("emergency", "assembly_point", 4500), ("leisure", "park", 4000))
        for tip in ("node", "way", "relation")
    )
    query = f"[out:json][timeout:20];({filtre});out center 25;"
    try:
        resp = requests.post("https://overpass-api.de/api/interpreter",
                             data={"data": query}, timeout=25,
                             headers={"User-Agent": "YanginTatbikat/1.0"})
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("elements"), list) or data.get("remark"):
            raise ValueError("Eksik sorgu yanıtı")
    except requests.Timeout:
        raise RuntimeError("Overpass aday sorgusu zaman aşımına uğradı.") from None
    except requests.HTTPError as exc:
        raise RuntimeError(f"Overpass aday sorgusu HTTP {exc.response.status_code} hatası verdi.") from None
    except (requests.RequestException, ValueError, TypeError):
        raise RuntimeError("Overpass aday sorgusundan geçerli yanıt alınamadı.") from None
    adaylar = []
    for el in data["elements"]:
        if not isinstance(el, dict):
            continue
        e_lat = el.get("lat", el.get("center", {}).get("lat"))
        e_lon = el.get("lon", el.get("center", {}).get("lon"))
        try:
            y, x = float(e_lat), float(e_lon)
            if not (-90 <= y <= 90 and -180 <= x <= 180):
                continue
        except (TypeError, ValueError):
            continue
        tags = el.get("tags", {})
        adaylar.append({"ad": tags.get("name") or tags.get("name:tr") or "İsimsiz aday",
                        "lat": y, "lon": x})
    return adaylar

@st.cache_data(ttl=3600)
def hizli_hava(lat, lon):
    try: return canli_hava_durumu_cek(lat, lon)
    except Exception: return {"ruzgar_10m_mih":15.,"bagil_nem":40,"ruzgar_yonu":180,"durum":"Yedek"}

@st.cache_data(ttl=300)
def hizli_nasa(lat, lon, cap):
    try: return nasa_aktif_yangin_tara(lat, lon, cap)
    except: return [], False

# ==============================================================================
# ARAYÜZ (SOL MENÜ)
# ==============================================================================
st.sidebar.header("📍 1. Konum Seçimi")
konum_yontemi = st.sidebar.radio("Konum Belirleme:", ["🔍 Bölge / Yer Ara", "📍 Canlı Konumumu Bul", "📌 Rapor merkezleri"])

if konum_yontemi == "🔍 Bölge / Yer Ara":
    aranan_yer = st.sidebar.text_input(
        "Bölge, Mahalle veya Yer Adı Yazıp Enter'a Basın:",
        placeholder="Örn: Manavgat"
    )

    if aranan_yer and len(aranan_yer.strip()) >= 3:
        # 1. Önce eşleşen son aramaları göster (Saat ikonuyla)
        eslesen_son = [
            s for s in st.session_state.son_aramalar
            if aranan_yer.strip().lower() in s["tam_ad"].lower()
        ]
        for idx, item in enumerate(eslesen_son[:2]):
            etiket = f"🕒 {item['ana_ad']}  •  {item['alt_detay']}" if item["alt_detay"] else f"🕒 {item['ana_ad']}"
            if st.sidebar.button(etiket, key=f"son_{idx}", use_container_width=True):
                st.session_state.kullanici_lat = item["lat"]
                st.session_state.kullanici_lon = item["lon"]
                st.session_state.secili_adres = item["tam_ad"]
                st.rerun()

        # 2. Canlı arama önerilerini göster (Konum ikonuyla)
        oneriler = konum_onerileri_getir(aranan_yer.strip())
        if oneriler:
            for idx, oneri in enumerate(oneriler):
                etiket = f"📍 {oneri['ana_ad']}  •  {oneri['alt_detay']}" if oneri["alt_detay"] else f"📍 {oneri['ana_ad']}"
                if st.sidebar.button(etiket, key=f"oneri_{idx}", use_container_width=True):
                    st.session_state.kullanici_lat = oneri["lat"]
                    st.session_state.kullanici_lon = oneri["lon"]
                    st.session_state.secili_adres = oneri["tam_ad"]
                    # Son aramalara ekle (tekrar etmeden en üste)
                    st.session_state.son_aramalar = [
                        s for s in st.session_state.son_aramalar if s["tam_ad"] != oneri["tam_ad"]
                    ]
                    st.session_state.son_aramalar.insert(0, oneri)
                    st.session_state.son_aramalar = st.session_state.son_aramalar[:5]
                    st.rerun()
        else:
            st.sidebar.caption("❌ Eşleşen bölge bulunamadı.")
elif konum_yontemi == "📌 Rapor merkezleri":
    merkezler = {
        "Başakşehir": (41.0973, 28.7961),
        "Manavgat": (36.8844, 31.3534),
        "Marmaris": (36.8247, 28.2260),
        "Aydıncık": (36.2175, 33.2569),
    }
    merkez = st.sidebar.selectbox("Sabit deney başlangıcı", list(merkezler))
    st.session_state.kullanici_lat, st.session_state.kullanici_lon = merkezler[merkez]
    st.session_state.secili_adres = merkez + " (rapor merkezi)"
else:
    loc = get_geolocation()
    if loc and loc.get('coords'):
        st.session_state.kullanici_lat, st.session_state.kullanici_lon = loc['coords']['latitude'], loc['coords']['longitude']
        st.session_state.secili_adres = "Canlı GPS Konumunuz"
        st.toast("Konum Alındı!", icon="✅")

k_lat, k_lon = st.session_state.kullanici_lat, st.session_state.kullanici_lon
st.sidebar.info(f"📍 **Merkez Hedef:** {st.session_state.secili_adres}\n\n`{k_lat:.4f} | {k_lon:.4f}`")

st.sidebar.markdown("---")
st.sidebar.header("🎯 2. Çalışma Modu")
calisma_modu = st.sidebar.radio(
    "Lütfen bir mod seçin:",
    [
        "🔥 Yatay Düzlem Tatbikat (Jüri Sandbox)",
        "🗺️ Kuşbakışı Tatbikat (Harita)",
        "🛰️ Canlı Uydu · EONET olayları (Harita)"
    ]
)

st.sidebar.markdown("---")
st.sidebar.header("Yol deneyi")
tahliye_secenegi = st.sidebar.radio(
    "Hareket türü",
    ["Yürüme", "Araba"],
    horizontal=True
)

if calisma_modu in ["🔥 Yatay Düzlem Tatbikat (Jüri Sandbox)", "🗺️ Kuşbakışı Tatbikat (Harita)"]:
    st.sidebar.markdown("---")
    st.sidebar.header("⚙️ 3. Tatbikat Ayarları")
    sim_km = st.sidebar.slider("🔥 Yangın Mesafesi (km)", 0.5, 30.0, 2.5, 0.5)
    yangin_acisi = st.sidebar.slider("🧭 Yangın Çıkış Yönü (Derece)", 0, 360, 315, 15)
    y_lat, y_lon = hedef_nokta_hesapla(k_lat, k_lon, sim_km, yangin_acisi)
else:
    yanginlar, durum = hizli_nasa(k_lat, k_lon, 50.0)
    if yanginlar:
        yanginlar.sort(key=lambda r:r["mesafe_km"])
        y_lat, y_lon = yanginlar[0]["lat"], yanginlar[0]["lon"]
    else:
        st.warning("Yeterli olay verisi yok. Bu, yangın olmadığını göstermez." if durum else "EONET sorgusu başarısız.")
        st.stop()
    st.write("En yakın EONET olay kaydı",yanginlar[0]["baslik"],yanginlar[0]["tarih"])
mesafe_m, kullanici_acisi = mesafe_ve_aci_hesapla(y_lat, y_lon, k_lat, k_lon)
live = "Uydu" in calisma_modu
if live:
    hava = hizli_hava(k_lat,k_lon)
    if hava.get("durum") != "Canlı API Verisi Alındı":
        st.error("Hava verisi alınamadı. Canlı hesap durduruldu.")
        st.stop()
    r_kmh, r_yon = hava["ruzgar_10m_mih"]*1.60934, float(hava["ruzgar_yonu"])
    st.warning("EONET olay kaydı anlık yangın sınırı değildir. Rüzgâr önbellekte bir saat kalabilir. Yakıt, nem ve eğim aşağıdaki varsayımlardır.")
else:
    st.sidebar.subheader("Meteoroloji")
    sim_ruzgar = r_kmh = st.sidebar.slider("Rüzgâr hızı (km/sa, 10 m)",0.,100.,25.,1.)
    r_yon = st.sidebar.slider("Rüzgârın geldiği yön (°)",0,360,315)
st.sidebar.subheader("V38 • Çok sınıflı yakıt")
model = st.sidebar.selectbox("Yakıt modeli", list(MODELS), index=3, format_func=lambda k:f"{k} · {MODELS[k]}")
dead = st.sidebar.number_input("Ölü yakıt nemi (%)",0.,100.,7.8,0.1,format="%.1f")
living = st.sidebar.number_input("Canlı yakıt nemi (%)",1.,300.,100.,1.)
slope = st.sidebar.slider("Yangının yukarı eğimi (%)",0,100,0)
egim = slope/100
st.sidebar.caption("Ölü nemi üç ölü sınıfa, canlı nemi varsa canlı sınıflara uygulanır. Nem kuru ağırlığa göredir. Eğim yangın içindir. Haritada yürüme hızı sabittir.")
R_head = ros(model,r_kmh,dead/100,egim,living/100)
ecc = math.sqrt(1-1/3.4**2)
theta = math.radians(r_yon+180-kullanici_acisi)
R_kul = R_head*(1-ecc)/(1-ecc*math.cos(theta))
st.subheader(f"V38 · {MODELS[model]}")
c1,c2,c3=st.columns(3)
c1.metric("Baş yayılma hızı",f"{R_head:.2f} m/dk")
c2.metric("Alevde rüzgâr",f"{r_kmh*.4:.1f} km/sa")
c3.metric("Merkeze model süresi",f"{mesafe_m/R_kul:.1f} dk" if R_kul>0.001 else "Hesaplanmadı")
st.caption(f"Merkeze uzaklık {mesafe_m:.0f} m · Elips oranı 3,4 · Rüzgârın yokuş yukarı estiği varsayılır. Yakıt türü saha ölçümü değildir.")
if R_head>0.001:
    semi_major = R_head*180/(1+ecc)
    area_ha = math.pi*semi_major**2/3.4/10000
    st.caption(f"Üç saatlik elips alanı {area_ha:.2f} ha · Sabit hızla geometrik hesap, gözlenen yanmış alan değildir.")
if R_head<=0.001:
    st.warning("Hesaplanan hız sıfıra yakın. Bu, yangın tehlikesinin bulunmadığı anlamına gelmez.")
    st.stop()
if calisma_modu.startswith("🔥"):
    zemin_renk, bitki_ikon = "#556B2F", "🌱" if model in (1,2,3) else "🌳"

    x_noktalari = [0, mesafe_m]
    y_noktalari = [0, mesafe_m * egim]
    max_y = max(y_noktalari)
    min_y = min(y_noktalari)

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=x_noktalari, y=y_noktalari, fill='tozeroy', mode='lines',
        line=dict(color=zemin_renk, width=5), name="Arazi Yapısı"
    ))

    agac_sayisi = 6
    x_agaclar = [i * (mesafe_m/agac_sayisi) for i in range(1, agac_sayisi)]
    y_agaclar = [x * egim for x in x_agaclar]
    fig.add_trace(go.Scatter(
        x=x_agaclar, y=y_agaclar, mode='text',
        text=[bitki_ikon]*len(x_agaclar), textfont=dict(size=35), hoverinfo="none", showlegend=False
    ))

    fig.add_trace(go.Scatter(
        x=[0], y=[0], mode='markers+text',
        marker=dict(size=20, color="red", symbol="star"), text=["🔥 YANGIN"],
        textposition="top center", textfont=dict(color="red", size=15, family="Arial Black"), name="Başlangıç"
    ))
    fig.add_trace(go.Scatter(
        x=[mesafe_m], y=[mesafe_m * egim], mode='markers+text',
        marker=dict(size=20, color="blue", symbol="circle"), text=["🧍 HEDEF (Siz)"],
        textposition="top center", textfont=dict(color="blue", size=14, family="Arial Black"), name="Kullanıcı"
    ))

    ruzgar_etkisi_dx = math.cos(math.radians(r_yon + 180 - kullanici_acisi))
    sky_y = max_y + (mesafe_m * 0.3)
    ok_baslangic_x = mesafe_m / 2
    ok_bitis_x = ok_baslangic_x + (ruzgar_etkisi_dx * (sim_ruzgar * 25))
    
    if sim_ruzgar > 0:
        fig.add_annotation(
            x=ok_bitis_x, y=sky_y, ax=ok_baslangic_x, ay=sky_y,
            xref="x", yref="y", axref="x", ayref="y",
            showarrow=True, arrowhead=3, arrowsize=2, arrowwidth=4, arrowcolor="gray",
            text=f"🌬️ {sim_ruzgar} km/sa Rüzgar", font=dict(size=14, color="gray"), yshift=10
        )

    fig.update_layout(
        title="<b>📐 JÜRİ TATBİKATI: YATAY DÜZLEM FİZİK SİMÜLASYONU</b>",
        xaxis=dict(title="Mesafe (Metre)", showgrid=False, zeroline=False),
        yaxis=dict(title="Rakım / Eğim", showgrid=False, zeroline=False, range=[min_y - (mesafe_m*0.15), sky_y + (mesafe_m*0.2)]),
        plot_bgcolor="white", height=500, margin=dict(l=20, r=20, t=50, b=20)
    )
    st.plotly_chart(fig)


else:
    harita((k_lat,k_lon),(y_lat,y_lon),R_head,(r_yon+180)%360,tahliye_secenegi=="Araba",nokta_adaylari_getir)


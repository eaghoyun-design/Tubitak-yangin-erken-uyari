import streamlit as st
import folium
import requests
import math
import plotly.graph_objects as go
from streamlit_folium import st_folium
from streamlit_js_eval import get_geolocation
from api_servisi import (
    canli_hava_durumu_cek, yakit_nemi_hesapla, 
    rakim_ve_egim_hesapla, nasa_aktif_yangin_tara
)
from varis import mesafe_ve_aci_hesapla, eliptik_hiz_ve_varis_suresi
from rothermel import rothermel_ros

from panel import demo,harita
st.title("Orman yangını · Yol ve zaman deneyi")
st.warning("Eğitim ve tatbikat içindir. Gerçek bir yangında bu modeli yol tarifi veya tahliye kararı için kullanmayın.")
if st.sidebar.radio("Çalışma alanı",["Örnek deneyler","Harita ve tatbikat"])=="Örnek deneyler":
    demo()
    st.stop()
if "kullanici_lat" not in st.session_state: st.session_state.kullanici_lat = 41.0973 
if "kullanici_lon" not in st.session_state: st.session_state.kullanici_lon = 28.7961
if "secili_adres" not in st.session_state: st.session_state.secili_adres = "Başakşehir, İstanbul"
if "son_aramalar" not in st.session_state: st.session_state.son_aramalar = []

# ==============================================================================
# FİZİKSEL YAYILMA HIZINA GÖRE KUSURSUZ SIRALANMIŞ MODELLER
# ==============================================================================
GELISTIRILMIS_YAKIT_MODELLERI = {
    "Kuru Yapraklı Meşe Ormanı": {"w0": 1.12, "delta": 0.061, "mx": 0.30, "sigma_m": 6562},
    "Çam İbresi / Döküntü": {"w0": 0.65, "delta": 0.061, "mx": 0.25, "sigma_m": 8500},
    "Kozalaklı Sık Orman": {"w0": 2.69, "delta": 0.305, "mx": 0.25, "sigma_m": 6562},
    "Kısa Kuru Ot / Çayır": {"w0": 0.168, "delta": 0.305, "mx": 0.12, "sigma_m": 11483},
    "Kuru Tarım Alanı / Buğday": {"w0": 0.896, "delta": 0.305, "mx": 0.15, "sigma_m": 11483},
    "Uzun Otlar ve Sazlık": {"w0": 0.672, "delta": 0.762, "mx": 0.25, "sigma_m": 4921},
    "Seyrek Çalı / Fundalık": {"w0": 0.448, "delta": 0.61, "mx": 0.20, "sigma_m": 6562},
    "Maki / Sık Çalı": {"w0": 1.12, "delta": 1.829, "mx": 0.20, "sigma_m": 6562}
}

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
def otonom_zemin_analizi(lat, lon):
    yakitlar = list(GELISTIRILMIS_YAKIT_MODELLERI.keys())
    def kelimeyle_bul(ak):
        for y in yakitlar:
            if any(k in y for k in ak): return y
        return yakitlar[0]
    if lat < 38.5 and lon < 34.0: return kelimeyle_bul(["Maki", "Çalı"]), "📍 Ege/Akdeniz"
    elif lat > 40.0 and lon > 31.0: return kelimeyle_bul(["Kozalak", "Orman"]), "📍 Karadeniz"
    else: return kelimeyle_bul(["Tarım", "Ot"]), "📍 İç/Doğu Anadolu"

def otonom_toprak_analizi(yakit_adi):
    if "Orman" in yakit_adi or "Kozalak" in yakit_adi or "İbre" in yakit_adi: return 40, 20, "Kahverengi Orman (Dengeli Tınlı)"
    elif "Çalı" in yakit_adi or "Maki" in yakit_adi or "Funda" in yakit_adi: return 30, 40, "Terra Rossa (Yüksek Kil)"
    else: return 55, 15, "Bozkır / Kestane (Kumlu ve Kurak)"

@st.cache_data(ttl=3600)
def hizli_hava(lat, lon):
    try: return canli_hava_durumu_cek(lat, lon)
    except Exception: return {"ruzgar_10m_mih":15.,"bagil_nem":40,"ruzgar_yonu":180,"durum":"Yedek"}

@st.cache_data(ttl=3600)
def hizli_egim(y_lat, y_lon, k_lat, k_lon, mesafe):
    try: return rakim_ve_egim_hesapla(y_lat, y_lon, k_lat, k_lon, mesafe)
    except Exception: return None,None,None
        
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
        placeholder="Örn: Kocaeli körfez"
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
rakim1, rakim2, oto_egim = hizli_egim(y_lat, y_lon, k_lat, k_lon, mesafe_m)
hava = hizli_hava(k_lat, k_lon)

if oto_egim is None or hava.get("durum")!="Canlı API Verisi Alındı":
    if "Uydu" in calisma_modu:
        st.error("Güncel hava veya yükselti alınamadı. Canlı hesap durduruldu.")
        st.stop()
    st.info("Bazı çevre verileri alınamadı. Tatbikatta aşağıdaki elle ayarlanabilir değerler kullanılıyor.")
    if oto_egim is None: oto_egim=0.
oto_yakit, analiz = otonom_zemin_analizi(k_lat, k_lon)
oto_kum, oto_kil, toprak_tipi = otonom_toprak_analizi(oto_yakit)

if calisma_modu in ["🔥 Yatay Düzlem Tatbikat (Jüri Sandbox)", "🗺️ Kuşbakışı Tatbikat (Harita)"]:
    st.sidebar.markdown("**☁️ Meteoroloji**")
    sim_ruzgar = st.sidebar.slider("Rüzgar Hızı (km/sa)", 0.0, 100.0, 25.0, 1.0)
    sim_yon = st.sidebar.slider("Rüzgarın Geldiği Yön (Derece)", 0, 360, int(hava["ruzgar_yonu"]), 1)
    sim_nem = st.sidebar.slider("Bağıl Nem (%)", 5, 100, max(5,int(hava["bagil_nem"])), 1)

    st.sidebar.markdown("**🌿 Bitki & Toprak (Fizik)**")
    y_liste = list(GELISTIRILMIS_YAKIT_MODELLERI.keys())
    s_yakit = st.sidebar.selectbox("Manuel Yakıt Modeli", y_liste, index=y_liste.index(oto_yakit) if oto_yakit in y_liste else 0)
    
    c_kum, c_kil = st.sidebar.columns(2)
    sim_kum = c_kum.number_input("Kum (%)", 0, 100, oto_kum)
    sim_kil = c_kil.number_input("Kil (%)", 0, 100, oto_kil)

    sim_egim_y = st.sidebar.slider("Arazi Eğimi (%)", -100, 100, min(100,int(oto_egim*100)), 1)

    r_mih = sim_ruzgar / 1.60934
    r_kmh = sim_ruzgar
    r_yon = float(sim_yon)
    nem, yakit = float(sim_nem), GELISTIRILMIS_YAKIT_MODELLERI[s_yakit]
    kum, kil = sim_kum, sim_kil
    egim = sim_egim_y / 100.0
    secilen_bitki_adi = s_yakit
else:
    r_mih, r_kmh, r_yon, nem = hava["ruzgar_10m_mih"], hava["ruzgar_10m_mih"] * 1.60934, float(hava["ruzgar_yonu"]), hava["bagil_nem"]
    yakit, egim = GELISTIRILMIS_YAKIT_MODELLERI[oto_yakit], oto_egim
    kum, kil = oto_kum, oto_kil
    secilen_bitki_adi = oto_yakit

    st.warning("EONET olay noktası, yangının anlık sınırını göstermez. Hava verileri bir saate kadar önbellekte kalabilir.")

# --- FİZİK HESAPLARI ---
_, gercek_nem = yakit_nemi_hesapla(nem, kum, kil)
try:
    R_head = rothermel_ros(yakit["w0"], yakit["delta"], yakit["mx"], yakit["sigma_m"], 18622, 513, 0.0555, 0.010, gercek_nem, r_mih * 26.8224 * 0.4, egim)
    R_kul, sure_dk = eliptik_hiz_ve_varis_suresi(R_head, r_mih, (r_yon + 180.0) % 360.0, kullanici_acisi, mesafe_m)
    if R_head <= 0.001 or R_kul <= 0.001 or math.isnan(R_kul) or math.isnan(sure_dk): R_kul, sure_dk = 0.0, 0.0

except Exception:
    st.error("Yayılma hızı hesaplanamadı.")
    st.stop()
saat, dakika = (int(sure_dk // 60), int(sure_dk % 60)) if sure_dk > 60 else (0, int(sure_dk))
sure_metin = f"{saat} sa {dakika} dk" if sure_dk > 60 else f"{sure_dk:.0f} dk"
m_km = mesafe_m / 1000.0

# ------------------------------------------------------------------------------
# EKOLOJİK/EKONOMİK HASAR HESAPLAMASI (ELİPS ALAN FORMÜLÜ)
# ------------------------------------------------------------------------------
L_3saat = R_head * 180 
lw_ratio = 1.0 + 0.12 * r_kmh 
W_3saat = L_3saat / lw_ratio if lw_ratio > 0 else L_3saat 
alan_m2 = (math.pi * L_3saat * W_3saat) / 4.0
tahmini_hektar = alan_m2 / 10000.0
# --- METRİKLER VE ALARMLAR ---
c1, c2, c3, c4 = st.columns(4)
c1.metric("🌬️ Rüzgar / Eğim", f"{r_kmh:.1f} km/sa", f"Eğim: %{egim*100:.0f}")
c2.metric("📏 Kuş Uçuşu Mesafe", f"{m_km:.2f} km", f"{mesafe_m:.0f} metre")

c3.metric("Baş yayılma hızı", f"{R_head:.2f} m/dk")
c4.metric("Varış modülü · Tahmini süre",sure_metin if R_kul>0.001 else "Hesaplanamadı")
st.caption(f"Üç saatlik elips alanı {tahmini_hektar:.2f} hektar. Bu geometrik bir tahmindir. Varış modülü üstel elips, alan hesabı doğrusal oran, M4 ise deneydeki sabit 3,4 oranını kullanır.")
# GÖRSELLEŞTİRME (YATAY KESİT VEYA KUŞBAKIŞI HARİTA)
# ==============================================================================
if calisma_modu == "🔥 Yatay Düzlem Tatbikat (Jüri Sandbox)":
    
    if secilen_bitki_adi == "Kuru Yapraklı Meşe Ormanı":
        zemin_renk, bitki_ikon = "#3A5F0B", "🌳"
    elif secilen_bitki_adi == "Çam İbresi / Döküntü":
        zemin_renk, bitki_ikon = "#8B5A2B", "🍂"
    elif secilen_bitki_adi == "Kozalaklı Sık Orman":
        zemin_renk, bitki_ikon = "#1B4D3E", "🌲"
    elif secilen_bitki_adi == "Kısa Kuru Ot / Çayır":
        zemin_renk, bitki_ikon = "#9ACD32", "🌱"
    elif secilen_bitki_adi == "Kuru Tarım Alanı / Buğday":
        zemin_renk, bitki_ikon = "#DAA520", "🌾"
    elif secilen_bitki_adi == "Uzun Otlar ve Sazlık":
        zemin_renk, bitki_ikon = "#7CFC00", "🎋"
    elif secilen_bitki_adi == "Seyrek Çalı / Fundalık":
        zemin_renk, bitki_ikon = "#A0522D", "🪨"
    elif secilen_bitki_adi == "Maki / Sık Çalı":
        zemin_renk, bitki_ikon = "#556B2F", "🌿"
    else:
        zemin_renk, bitki_ikon = "#9ACD32", "🌱"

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


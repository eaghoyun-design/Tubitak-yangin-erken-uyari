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

st.set_page_config(page_title="TÜBİTAK 2204-A | Erken Uyarı", layout="wide")
st.title("🛰️ NASA Destekli Otonom Orman Yangını Erken Uyarı Paneli")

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

"""
api_servisi.py - Hava Durumu, Toprak, Rakım (Eğim) ve NASA Uydu Servisi (Tam Sürüm)
"""
import requests
from rothermel import FT

LB_FT2 = 4.8824  # 1 lb/ft2 = 4.8824 kg/m2

# Türkiye Geneli Pilot Bölgeler (Gerçek Koordinat ve Toprak Dokusu Verileri)
BOLGELER = {
    "1": {"ad": "Trabzon - Arsin (Doğu Karadeniz)", "lat": 40.9150, "lon": 39.9250, "kum": 58, "kil": 16},
    "2": {"ad": "Ordu - Mesudiye (Orta Karadeniz)", "lat": 40.4550, "lon": 37.7750, "kum": 42, "kil": 28},
    "3": {"ad": "Kastamonu - Küre (Batı Karadeniz)", "lat": 41.8050, "lon": 33.7150, "kum": 35, "kil": 34},
    "4": {"ad": "Muğla - Marmaris (Ege / Kızılçam)", "lat": 36.8550, "lon": 28.2650, "kum": 62, "kil": 14},
    "5": {"ad": "Antalya - Manavgat (Akdeniz)", "lat": 36.7850, "lon": 31.4450, "kum": 55, "kil": 20},
    "6": {"ad": "İzmir - Menderes (Ege)", "lat": 38.2500, "lon": 27.1300, "kum": 60, "kil": 18},
    "7": {"ad": "İstanbul - Aydos Ormanı (Marmara)", "lat": 40.9350, "lon": 29.2350, "kum": 45, "kil": 25},
    "8": {"ad": "Çanakkale - Kazdağları (Marmara)", "lat": 39.6950, "lon": 26.8350, "kum": 50, "kil": 22}
}

YAKIT_MODELLERI = {
    "Kısa Kuru Ot / Çayır (Model 1)": {
        "w0": 0.034 * LB_FT2, "delta": 1.0 * FT, "mx": 0.12, "sigma_m": 3500 / FT
    },
    "Karadeniz Orman Altı Yaprak Döküntüsü (Model 8 / TL3)": {
        "w0": 0.115 * LB_FT2, "delta": 0.2 * FT, "mx": 0.30, "sigma_m": 2000 / FT
    },
    "Sık Çalılık ve Fındık Bahçesi Altı (Model 5)": {
        "w0": 0.092 * LB_FT2, "delta": 2.0 * FT, "mx": 0.20, "sigma_m": 2000 / FT
    }
}

def canli_hava_durumu_cek(lat, lon):
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        f"&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m"
        f"&wind_speed_unit=mph"
    )
    try:
        r = requests.get(url, timeout=5)
        data = r.json()["current"]
        return {
            "sicaklik": data["temperature_2m"],
            "bagil_nem": data["relative_humidity_2m"],
            "ruzgar_10m_mih": data["wind_speed_10m"],
            "ruzgar_yonu": data["wind_direction_10m"],
            "durum": "Canlı API Verisi Alındı"
        }
    except Exception:
        return {
            "sicaklik": 22.0, "bagil_nem": 40.0,
            "ruzgar_10m_mih": 12.0, "ruzgar_yonu": 180,
            "durum": "Çevrimdışı Yedek Veri"
        }

def yakit_nemi_hesapla(bagil_nem, kum_orani, kil_orani):
    baz_nem = max(0.04, min(0.25, (bagil_nem / 100.0) * 0.22))
    toprak_etkisi = ((kil_orani - kum_orani) / 100.0) * 0.025
    gercek_nem = max(0.03, min(0.35, baz_nem + toprak_etkisi))
    return baz_nem, gercek_nem

def rakim_ve_egim_hesapla(lat1, lon1, lat2, lon2, mesafe_m):
    url = f"https://api.open-meteo.com/v1/elevation?latitude={lat1},{lat2}&longitude={lon1},{lon2}"
    try:
        r = requests.get(url, timeout=5)
        elevs = r.json()["elevation"]
        rakim1, rakim2 = elevs[0], elevs[1]
        yukseklik_farki = rakim2 - rakim1
        if mesafe_m > 0:
            egim_frac = max(0.0, yukseklik_farki / mesafe_m)
        else:
            egim_frac = 0.0
        return rakim1, rakim2, egim_frac
    except Exception:
        return None, None, None

def nasa_aktif_yangin_tara(hedef_lat, hedef_lon, yaricap_km=50.0):
    # days=3 parametresi ile sadece son 3 gün içindeki gerçek aktif yangınlar taranır
    url = "https://eonet.gsfc.nasa.gov/api/v3/events?category=wildfires&status=open&days=3"
    try:
        r = requests.get(url, timeout=6)
        events = r.json().get("events", [])
        bulunan_yanginlar = []
        for ev in events:
            for geo in ev.get("geometry", []):
                coords = geo.get("coordinates", [])
                if len(coords) >= 2 and isinstance(coords[0], (int,float)) and isinstance(coords[1], (int,float)):
                    f_lon, f_lat = coords[0], coords[1]
                    from varis import mesafe_ve_aci_hesapla
                    fark_km = mesafe_ve_aci_hesapla(hedef_lat,hedef_lon,f_lat,f_lon)[0] / 1000
                    if fark_km <= yaricap_km:
                        bulunan_yanginlar.append({
                            "baslik": ev.get("title", "Termal Anomali"),
                            "lat": f_lat,
                            "lon": f_lon,
                            "mesafe_km": fark_km,
                            "tarih": geo.get("date", "Güncel"),
                            "kaynak": "NASA EONET / VIIRS Canlı Uydu"
                        })
        return bulunan_yanginlar, True
    except Exception:
        return [], False
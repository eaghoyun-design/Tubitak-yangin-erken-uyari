import math
import requests
from rothermel import rothermel_ros

# 28 Temmuz 2021 Manavgat yangını (Yeniköy çevresi başlangıç koordinatı)
LAT, LON = 36.8700, 31.4800
KUM, KIL = 55, 20  # api_servisi.py Manavgat toprak profili

url = (
    f"https://archive-api.open-meteo.com/v1/archive?"
    f"latitude={LAT}&longitude={LON}"
    f"&start_date=2021-07-28&end_date=2021-07-29"
    f"&hourly=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m"
    f"&wind_speed_unit=kmh&timezone=Europe%2FIstanbul"
)
data = requests.get(url, timeout=15).json()["hourly"]

print("SAAT (TSİ)       | SICAKLIK | NEM (%) | RÜZGÂR (km/sa) | GELİŞ YÖNÜ (°) | GİDİŞ YÖNÜ (°)")
secili_saatler = []
for i, t in enumerate(data["time"]):
    if t.startswith("2021-07-28T12") or t.startswith("2021-07-28T13") or t.startswith("2021-07-28T14") or t.startswith("2021-07-28T15") or t.startswith("2021-07-28T16") or t.startswith("2021-07-28T17"):
        sic = data["temperature_2m"][i]
        rh = data["relative_humidity_2m"][i]
        w10 = data["wind_speed_10m"][i]
        w_dir = data["wind_direction_10m"][i]
        gidis = (w_dir + 180) % 360
        print(f"{t} | {sic:6.1f}°C | {rh:7.1f} | {w10:14.1f} | {w_dir:14.0f} | {gidis:14.0f}")
        secili_saatler.append((rh, w10, gidis))

# İlk 3 saat (12:00-15:00 TSİ) ortalaması ile rothermel.py testi
ort_rh = sum(x[0] for x in secili_saatler[:4]) / 4
ort_w10 = sum(x[1] for x in secili_saatler[:4]) / 4
baz_nem = max(0.04, min(0.25, (ort_rh / 100.0) * 0.22))
mf = max(0.03, min(0.35, baz_nem + ((KIL - KUM) / 100.0) * 0.025))
u_mid = (ort_w10 / 1.60934) * 26.8224 * 0.4

profiller = {
    "Çam İbresi / Döküntü":   {"w0": 0.650, "delta": 0.061, "mx": 0.25, "sigma_m": 8500},
    "Kozalaklı Sık Orman":    {"w0": 2.690, "delta": 0.305, "mx": 0.25, "sigma_m": 6562},
    "Seyrek Çalı / Fundalık": {"w0": 0.448, "delta": 0.610, "mx": 0.20, "sigma_m": 6562},
    "Maki / Sık Çalı":        {"w0": 1.120, "delta": 1.829, "mx": 0.20, "sigma_m": 6562},
}

print(f"\nİlk 3 saat ort.: RH=%{ort_rh:.1f}, Mf=%{mf*100:.1f}, V_10m={ort_w10:.1f} km/sa")
for ad, p in profiller.items():
    r = rothermel_ros(p["w0"], p["delta"], p["mx"], p["sigma_m"], 18622, 513, 0.0555, 0.010, mf, u_mid, 0.15)
    L = r * 180.0
    ha_proto = (math.pi * L * (L / (1.0 + 0.12 * ort_w10))) / 40000.0
    ha_alex = (math.pi * L * (L / (1.0 + 0.00120 * (ort_w10 ** 2.154)))) / 40000.0
    print(f"{ad:24s} | R={r:6.2f} m/dk | 3s L={L:7.0f} m | Proto={ha_proto:8.1f} ha | Alex85={ha_alex:8.1f} ha")

"""
Rothermel (1972) yüzey yangını yayılma modeli - tek sınıflı yakıt.
Formüller Rothermel (1972) ve Albini (1976)'ya göre İngiliz birimlerinde
kalibre edilmiştir (sigma 1/ft, hız ft/dk). Bu yüzden fonksiyon girdileri
SI alır, içeride İngiliz birimlerine çevirir, sonucu m/dk döndürür.
"""
import math

FT = 0.3048  # 1 ft = 0.3048 m


def rothermel_ros(w0, delta, mx, sigma_m, h, rho_p, s_t, s_e,
                  m_f, u_m_min, slope_frac):
    """
    w0         : yakıt yükü (kg/m2)
    delta      : yakıt yatağı derinliği (m)
    mx         : sönme nemi (oran, örn 0.12)
    sigma_m    : yüzey/hacim oranı (1/m)
    h          : ısı içeriği (kJ/kg)
    rho_p      : parçacık yoğunluğu (kg/m3)
    s_t, s_e   : toplam / etkin mineral içeriği (oran)
    m_f        : yakıt nemi (oran, örn 0.06 = %6)
    u_m_min    : alev ortası rüzgar hızı (m/dk)
    slope_frac : eğim = tan(eğim açısı), örn %30 eğim = 0.30
    Döndürür   : yayılma hızı (m/dk)
    """
    # Yakıt nemi sönme nemine eşit veya büyükse yangın yayılmaz (tam 0.0 döner)
    if m_f >= mx:
        return 0.0

    sigma = sigma_m * FT          # 1/ft
    u_ft = u_m_min / FT           # ft/dk

    rho_b = w0 / delta
    beta = rho_b / rho_p
    beta_op = 3.348 * sigma ** -0.8189
    r = beta / beta_op

    xi = math.exp((0.792 + 0.681 * math.sqrt(sigma)) * (beta + 0.1)) \
        / (192 + 0.2595 * sigma)

    A = 133 * sigma ** -0.7913
    g_max = sigma ** 1.5 / (495 + 0.0594 * sigma ** 1.5)
    gamma = g_max * r ** A * math.exp(A * (1 - r))

    eta_s = min(1.0, 0.174 * s_e ** -0.19)
    rm = min(m_f / mx, 1.0)
    eta_M = max(0.0, 1 - 2.59 * rm + 5.11 * rm ** 2 - 3.52 * rm ** 3)

    w_n = w0 * (1 - s_t)
    I_R = gamma * w_n * h * eta_M * eta_s

    eps = math.exp(-138 / sigma)
    Q_ig = 581 + 2594 * m_f

    C = 7.47 * math.exp(-0.133 * sigma ** 0.55)
    B = 0.02526 * sigma ** 0.54
    E = 0.715 * math.exp(-3.59e-4 * sigma)
    phi_w = C * u_ft ** B * r ** -E if u_ft > 0 else 0.0
    phi_s = 5.275 * beta ** -0.3 * slope_frac ** 2

    # Maksimum etkin rüzgar sınırı (Rothermel 1972): U_max = 0.9 * I_R
    # I_R bu formülde BTU/ft2/dk olmalı (1 kJ/m2 = 0.088055 BTU/ft2)
    I_R_btu = I_R * 0.088055
    phi_max = C * (0.9 * I_R_btu) ** B * r ** -E if I_R_btu > 0 else 0.0
    phi_E = min(phi_w + phi_s, phi_max)

    return I_R * xi * (1 + phi_E) / (rho_b * eps * Q_ig)


if __name__ == "__main__":
    # Anderson Fuel Model 1 (kısa ot): w0=0.034 lb/ft2, derinlik 1 ft,
    # sigma=3500 1/ft, sönme nemi %12
    LB_FT2 = 4.8824      # 1 lb/ft2 = 4.8824 kg/m2
    MIH = 26.8224        # 1 mi/h = 26.8224 m/dk
    CH_PER_MIN = 20.1168 / 60  # 1 ch/h = 0.3352 m/dk

    for nem, ruzgar in [(0.06, 5), (0.06, 0), (0.06, 10), (0.10, 5)]:
        R = rothermel_ros(0.034 * LB_FT2, FT, 0.12, 3500 / FT, 18622, 513,
                          0.0555, 0.010, nem, ruzgar * MIH, 0.0)
        print(f"Nem %{nem*100:.0f}, rüzgar {ruzgar:>2} mi/h -> "
              f"{R:7.3f} m/dk = {R / CH_PER_MIN:7.2f} ch/h")
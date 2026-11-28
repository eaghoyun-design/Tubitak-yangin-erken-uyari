import math

def mesafe_ve_aci_hesapla(lat1, lon1, lat2, lon2):
    R_dunya = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0)**2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    mesafe_m = R_dunya * c

    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    aci_deg = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0

    return mesafe_m, aci_deg

def eliptik_hiz_ve_varis_suresi(R_head, ruzgar_mih, yangin_ilerleme_acisi, kullanici_acisi, mesafe_m):
    if R_head <= 0:
        return 0.0, float('inf')

    u_mid = ruzgar_mih * 0.4
    LB = 0.936 * math.exp(0.2566 * u_mid) + 0.461 * math.exp(-0.1548 * u_mid) - 0.397
    LB = max(1.0, min(LB, 8.0))

    e = math.sqrt(1.0 - (1.0 / (LB ** 2)))

    theta_deg = abs(yangin_ilerleme_acisi - kullanici_acisi) % 360.0
    if theta_deg > 180.0:
        theta_deg = 360.0 - theta_deg
    theta_rad = math.radians(theta_deg)

    R_theta = R_head * (1.0 - e) / (1.0 - e * math.cos(theta_rad))
    varis_dakika = mesafe_m / R_theta if R_theta > 0 else float('inf')

    return R_theta, varis_dakika
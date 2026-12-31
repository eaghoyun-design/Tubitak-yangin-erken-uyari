"""V20 M4: metre, dakika, doğudan saat yönünün tersine radyan."""
import math as m
from bisect import bisect_right
from varis import mesafe_ve_aci_hesapla as polar

def xy(merkez, nokta):
    r, deg = polar(*merkez, *nokta)
    a = m.radians(deg)
    return r*m.sin(a), r*m.cos(a)

def ornekler(yol, n):
    # Rota köşelerini eşit aralıklı kabul etmiyoruz.
    d = [0.]
    for a,b in zip(yol,yol[1:]):
        d.append(d[-1]+m.dist(a,b))
    if not m.isfinite(d[-1]) or d[-1]<=0 or n<2:
        raise ValueError("Geçersiz rota")
    for i in range(n):
        f=i/(n-1)
        if i==n-1:
            yield f,*yol[-1]
            continue
        s=d[-1]*f
        j=min(len(d)-2,bisect_right(d,s)-1)
        k=(s-d[j])/(d[j+1]-d[j])
        a,b=yol[j:j+2]
        yield f,a[0]+k*(b[0]-a[0]),a[1]+k*(b[1]-a[1])

def fark(yol, uzunluk, hiz, yon, bekleme, yaya=75., n=12):
    if not all(map(m.isfinite,(uzunluk,hiz,yon,bekleme,yaya))) or min(uzunluk,hiz,yaya)<=0 or bekleme<0:
        raise ValueError("Hız ve mesafe pozitif, gecikme negatif olmamalı.")
    e=m.sqrt(1-1/3.4**2)
    c,s=m.cos(yon),m.sin(yon)
    return min((m.hypot(x,y)-e*(x*c+y*s))/(hiz*(1-e))-bekleme-f*uzunluk/yaya
               for f,x,y in ornekler(yol,n))

def puan(uzunluk, d, aci):
    return 10000-200*d+0.25*uzunluk if d<=0 else uzunluk-45*min(d,35)+4*aci

def degerlendir(yollar, odak, bas, hiz, ilerleme, bekleme, yaya):
    _, referans=polar(*odak,*bas)
    sonuc=[]
    for r in yollar:
        hedef=(r['lat'],r['lon'])
        uzaklik,aci=polar(*bas,*hedef)
        sapma=abs((aci-referans+180)%360-180)
        m3=uzaklik+25*sapma+4500*(polar(*odak,*hedef)[0]<uzaklik)
        noktalar=[xy(odak,p) for p in r['pts']]
        L=r['metre']
        args=(noktalar,L,hiz,m.radians(90-ilerleme),bekleme,yaya)
        d=fark(*args)
        ince=fark(*args,n=241)
        sonuc.append(dict(r,m3=m3,m4=puan(L,d,sapma),d=d,ince=ince))
    return sonuc

def sec(rows,model):
    if not rows:
        return None
    if model=='M5':
        uygun=[r for r in rows if r['d']>0]
        return min(uygun,key=lambda r:r['metre']) if uygun else max(rows,key=lambda r:r['d'])
    return min(rows,key=lambda r:r[model.lower()])

def senaryo(r):
    a=r['aci_rad']
    x,y=r['r']*m.cos(a),r['r']*m.sin(a)
    d,b=r['d'],r['sapma']
    yol=[(d,0),(d+x/2-b*y,y/2+b*x),(d+x,y)]
    L=r['L']
    ilk=fark(yol,L,r['v'],0,r['bekleme'])
    son=fark(yol,L,r['v']*r['hiz_carpani'],r['donus_rad'],r['bekleme']+r['ek_gecikme'],75*r['yaya_carpani'],241)
    return dict(ad="Yol "+str(int(r['aday'])),metre=L,d=ilk,ince=son,m3=r['M3'],
                m4=puan(L,ilk,abs(m.degrees(a))),pts=yol)

def ikinci_kontrol(rows):
    """İki örneklemede de fark pozitifse ilk M4 puan sırasını koru."""
    return min((r for r in rows if r['d']>0 and r['ince']>0),
               key=lambda r:r['m4'],default=None)

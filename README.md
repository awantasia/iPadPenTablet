# iPadPenTablet

iPad'inizi Apple Pencil **basınç**, **eğim (tilt X/Y)**, **hover** ve **çift dokunma** desteğiyle **Windows (10/11)** ve **macOS** bilgisayarlarda Blender, Krita, Photoshop gibi uygulamalarda kullanabileceğiniz native grafik tablet sistemi.

## Klasör Yapısı

- `host-server/` — Python 3.11+ masaüstü sunucusu (Windows Ink `ctypes` + macOS `Quartz/CoreGraphics` + `usbmuxd` + mDNS/UDP + Tkinter arayüz)
- `ipad-app/` — Native SwiftUI + UIKit (iPadOS 16+) uygulaması (`project.yml` XcodeGen yapılandırmalı)
- `.github/workflows/build-ipa.yml` — `macos-latest` üzerinde otomatik imzasız `.ipa` derleme hattı
- `dist/` — PyInstaller ile üretilen çalıştırılabilir masaüstü çıktısı (`iPadPenHost.exe` / `iPadPenHost.app`)

---

## 1. Windows ve macOS'ta Çalıştırma

### Windows (10 / 11)
1. Hazır derlenmiş çıktıyı doğrudan çalıştırabilirsiniz:
   - `dist\iPadPenHost.exe`
   - Komut satırı (CLI) modu için: `dist\iPadPenHost.exe --cli`
   - Hızlı doğrulama için: `dist\iPadPenHost.exe --self-test`
2. Kaynak koddan çalıştırmak veya yeniden derlemek için:
   ```bat
   cd host-server
   pip install -r requirements.txt
   python main.py
   ```
   Tek dosya `.exe` üretmek için:
   ```bat
   cd host-server
   build_windows.bat
   ```
3. **USB Kablo Modu ön koşulu (Windows):** Microsoft Store'dan **Apple Devices** veya **iTunes** uygulamasını kurun. Bu paket `usbmuxd` servisini (`127.0.0.1:27015`) sağlar.

### macOS
1. Kaynak koddan çalıştırmak için:
   ```bash
   cd host-server
   pip3 install -r requirements.txt
   python3 main.py
   ```
2. `.app` paketi üretmek için:
   ```bash
   cd host-server
   chmod +x build_macos.sh
   ./build_macos.sh
   ```
   Çıktı `dist/iPadPenHost.app` olarak üretilir.
3. **macOS Erişilebilirlik İzni:** `Sistem Ayarları -> Gizlilik ve Güvenlik -> Erişilebilirlik` bölümünden Terminal veya `iPadPenHost.app` için izin verin; aksi halde `CGEvent` kalem ve kısayol olayları engellenir.
4. **USB Kablo Modu:** macOS'ta `usbmuxd` (`/var/run/usbmuxd`) yerleşik olarak gelir, ek sürücü gerekmez.

---

## 2. GitHub Actions Üzerinden `.ipa` İndirme

1. Bu klasörü yeni bir GitHub deposuna (public veya private) yükleyip `main` dalına push edin:
   ```bash
   git init
   git add .
   git commit -m "Initial iPadPenTablet"
   git branch -M main
   git remote add origin https://github.com/<KULLANICI>/<REPO>.git
   git push -u origin main
   ```
2. GitHub deposunda **Actions** sekmesini açın. **Build iPad IPA** iş akışı otomatik çalışacaktır (isterseniz **Run workflow** ile manuel olarak da tetikleyebilirsiniz).
3. İş akışı tamamlandığında sayfanın altındaki **Artifacts** bölümünden **`iPadPenTablet-ipa`** dosyasını indirip `.zip` arşivinden çıkarın. İçinden **`iPadPenTablet.ipa`** çıkacaktır.

---

## 3. Sideloadly / SideStore ile iPad'e Yükleme

### Sideloadly (Windows / macOS)
1. iPad'inizi USB kablosuyla bilgisayara bağlayın ve ekranda **"Bu Bilgisayara Güven"** onayını verin.
2. **Sideloadly** uygulamasını açın; üstte iPad'inizin göründüğünden emin olun.
3. `iPadPenTablet.ipa` dosyasını Sideloadly penceresine sürükleyip bırakın.
4. Apple ID'nizi girip **Start** düğmesine basın (ücretsiz Apple ID ile 7 gün geçerlidir, sonra yenilemeniz gerekir).
5. Kurulum bitince iPad'de `Ayarlar -> Genel -> VPN ve Aygıt Yönetimi` altından geliştirici profiline güvenin.

### SideStore (Kablosuz Yenileme)
1. iPad'inizde SideStore kuruluysa `iPadPenTablet.ipa` dosyasını iPad'e (**Dosyalar**) aktarın.
2. SideStore -> **My Apps** -> `+` düğmesiyle `iPadPenTablet.ipa` dosyasını seçip kurun.

---

## 4. USB ve Wi-Fi Bağlama + Blender / Krita Ayarları

### USB Kablo Modu (En Düşük Gecikme)
1. iPad'i USB kablosuyla bilgisayara bağlayın.
2. Bilgisayarda `iPadPenHost` uygulamasını açıp mod olarak **Otomatik** veya **USB Kablo** seçin.
3. iPad'de `iPadPenTablet` uygulamasını açıp üst çubuktan **USB** modunu seçin.
4. Uygulama yerel `9877` portunu dinler; bilgisayar `usbmuxd` üzerinden otomatik bağlanır ve durum göstergesi yeşile döner.

### Wi-Fi Modu (UDP + Bonjour)
1. Bilgisayar ve iPad'in aynı Wi-Fi ağında olduğundan emin olun.
2. Windows Güvenlik Duvarı sorarsa **UDP 9876** portuna ve `iPadPenHost.exe` uygulamasına izin verin.
3. iPad uygulamasında **Wi-Fi Otomatik** seçildiğinde bilgisayar `_ipadpen._udp` üzerinden otomatik bulunur. Bulunamazsa **Manuel IP** seçip `iPadPenHost` penceresinde görünen **Yerel IP** adresini girin.

### Blender Ayarları
- **Windows:** `Edit -> Preferences -> Input -> Tablet -> Tablet API` ayarını **`Windows Ink`** olarak seçin. (Eski `Wintab` yerine mutlaka `Windows Ink` olmalıdır.)
- **macOS:** Ek API ayarı gerekmez; macOS Erişilebilirlik izni aktifken Blender `Quartz` tablet basınç ve eğim verisini doğrudan okur.
- Sculpt / Grease Pencil modunda üst çubuktaki **Orta**, **Shift**, **Ctrl/⌘**, **Alt/⌥**, **Fırça -/+** düğmeleriyle rahat çalışabilirsiniz.

### Krita / Photoshop Ayarları
- **Krita (Windows):** `Settings -> Configure Krita -> Tablet Settings -> Windows 8+ Pointer Input (Windows Ink)` seçeneğini işaretleyip Krita'yı yeniden başlatın.
- **Photoshop (Windows):** Windows Ink varsayılan olarak açıktır; `PSUserConfig.txt` ile `UseSystemStylus 0` eklediyseniz kaldırın.
- **Basınç Eğrisi & En-Boy Kilidi:** iPad uygulamasında **Yumuşak / Doğrusal / Sert** eğriyi, masaüstü sunucuda **En-boy oranına kilitle (4:3)** seçeneğini açarak dairelerin ekranda bozulmadan çizilmesini sağlayın.

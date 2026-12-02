# kart-yazici — MIFARE "magic" kart UID aracı (NodeMCU ESP8266 + RC522)

NodeMCU ESP8266 ve RC522 okuyucu ile kartın UID'sini okuyan, yeni UID yazan ve yazılanı
bağımsız olarak doğrulayan bir Windows uygulaması + firmware.

*English:* A small Windows GUI + ESP8266 firmware to read, write and verify the UID of
UID-changeable ("magic") MIFARE Classic cards using an RC522 reader.

> **Uyarı / Warning:** Yalnızca sahibi olduğun kartlarda, yasal amaçla kullan. Erişim kontrol
> veya ödeme sistemlerinde başkasına ait kartı klonlamak için kullanılmamalıdır.
> Use only on cards you own and for lawful purposes.

## Gerekenler
- NodeMCU ESP8266 (CH340 veya CP210x sürücüsü) + RC522
- UID değiştirilebilir kart (gen1 "magic" veya gen2 "CUID"). Sıradan MIFARE Classic kartın
  UID'si **değişmez**; block 0 yazımı `NAK` ile reddedilir.
- Arduino IDE / `arduino-cli`, ESP8266 çekirdeği ve **RFID_MFRC522v2** kütüphanesi (firmware için)

## Kablolama (NodeMCU → RC522)
| RC522 | NodeMCU |
|-------|---------|
| SDA (SS) | D8 (GPIO15) |
| SCK | D5 |
| MOSI | D7 |
| MISO | D6 |
| RST | 3V3 veya D3 (sketch RST'yi kullanmaz) |
| 3.3V / GND | 3V3 / GND |

## Kurulum
1. `firmware/uid_tool/uid_tool.ino` dosyasını kartınıza yükleyin (`esp8266:esp8266:nodemcuv2`).
2. Release sayfasındaki `UIDTool.exe` dosyasını çalıştırın (kurulum gerekmez), COM portu seçip **Bağlan**'a basın.
3. **UID Oku** → yeni UID'yi 8 hex hane olarak yazın (örn. `11223344`) → **Yaz + Doğrula**.

UID alanı yalnızca 0-9 / A-F ve en fazla 8 karakter kabul eder; `88` ile başlayan UID geçersizdir.

## Uygulamayı kaynaktan derleme
```
pip install pyserial pyinstaller
pyinstaller --onefile --windowed --name UIDTool app/uid_tool.py
```

## Seri protokol (115200 baud, satır sonu `\n`)
| Komut | Cevap |
|-------|-------|
| `P` | `PONG UIDTOOL 1` |
| `R` | `UID:AABBCCDD SAK:08 TYPE:MIFARE 1KB` veya `ERR:NOCARD` |
| `W:AABBCCDD` | `OK:AABBCCDD`, `ERR:WRITE`, `ERR:NOCARD`, `ERR:BADUID`, `ERR:VERIFY:<uid>` |
| `K:<12 hex>` | Sektör 0 Key A (varsayılan `FFFFFFFFFFFF`) → `OK:KEY` |
| `G` | Karta yazmadan gen1 yedek kapıyı yoklar → `OK:BACKDOOR` / `ERR:NOBACKDOOR` |
| `H` | `OK:HALT` |
| `V` | Kayıt defteri tanı dökümü (`OK:DIAG`) |

Yazma sırası: önce gen1 yedek kapı (10 denemeye kadar), olmazsa gen2 doğrudan block 0 yazımı;
ardından kart yeniden seçilip UID okunarak doğrulanır.

## Notlar
- Port açılınca ESP8266 sıfırlanır ve RC522 varsayılan kayıtlara dönebilir; firmware her komutta
  anteni kontrol edip gerekirse `PCD_Init()` çağırır.
- `examples/original_changeuid/` kütüphanenin `ChangeUID` örneğidir (yalnızca SS pini 15'e
  uyarlandı). Yazarı Tom Clement, kamu malı.
- Kullanılan kütüphane: [Arduino_MFRC522v2](https://github.com/OSSLibraries/Arduino_MFRC522v2).

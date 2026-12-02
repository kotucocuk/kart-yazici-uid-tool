/*
 * UID Tool firmware - NodeMCU ESP8266 + RC522 (MFRC522v2 / RFID_MFRC522v2 kutuphanesi)
 *
 * Seri protokol (115200 baud, satir sonu \n):
 *   P                -> PONG UIDTOOL 1        (baglanti testi)
 *   R                -> UID:AABBCCDD SAK:08 TYPE:MIFARE 1KB     | ERR:NOCARD
 *   W:AABBCCDD       -> UID yaz, yazdiktan sonra karti tekrar okur:
 *                       OK:AABBCCDD            (yazildi ve kart ayni UID'yi veriyor)
 *                       ERR:WRITE              (yazma basarisiz: kart UID-degistirilebilir degil / anahtar yanlis)
 *                       ERR:NOCARD | ERR:BADUID | ERR:VERIFY:<okunan UID>
 *   K:AABBCCDDEEFF   -> Sektor 0 Key A degistir (varsayilan FFFFFFFFFFFF)   -> OK:KEY
 *   H                -> Karti HALT et                                        -> OK:HALT
 *
 * Kutuphanenin kendi hata mesajlari ayri satir olarak gelir; PC uygulamasi bunlari log'a yazar.
 * Pinler: SS = GPIO15 (D8), SCK=D5, MISO=D6, MOSI=D7, RST=3V3'e veya D3 (sketch RST'yi kullanmaz).
 */

#include <MFRC522v2.h>
#include <MFRC522DriverSPI.h>
#include <MFRC522DriverPinSimple.h>
#include <MFRC522Debug.h>
#include <MFRC522Hack.h>

MFRC522DriverPinSimple ss_pin(15);
MFRC522DriverSPI driver(ss_pin);
MFRC522 mfrc522(driver);
MFRC522Hack mfrc522Hack(mfrc522, true, &Serial);  // &Serial: kutuphane hata mesajlarini yazsin

MFRC522::MIFARE_Key key;
String line;

void setDefaultKey() {
  for (byte i = 0; i < 6; i++) key.keyByte[i] = 0xFF;
}

int hexNibble(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

// "AABBCC" -> bayt dizisi. Beklenen bayt sayisi tam tutmuyorsa false.
bool parseHex(const String &s, byte *out, size_t n) {
  if (s.length() != n * 2) return false;
  for (size_t i = 0; i < n; i++) {
    int hi = hexNibble(s[2 * i]), lo = hexNibble(s[2 * i + 1]);
    if (hi < 0 || lo < 0) return false;
    out[i] = (hi << 4) | lo;
  }
  return true;
}

void printHex(const byte *b, byte n) {
  for (byte i = 0; i < n; i++) {
    if (b[i] < 0x10) Serial.print('0');
    Serial.print(b[i], HEX);
  }
}

// Karti (bostaki ya da HALT'taki) uyandirip secer. UID mfrc522.uid'de.
// Reset hatti (RST) ESP reset'inde RC522'yi sifirlayabilir: anten kapaliysa yeniden baslat.
void ensureInit() {
  byte tx = driver.PCD_ReadRegister(MFRC522::PCD_Register::TxControlReg);
  if ((tx & 0x03) != 0x03) {
    mfrc522.PCD_Init();
  }
}

bool selectCard() {
  ensureInit();
  mfrc522.PCD_StopCrypto1();
  // Once REQA (bosta kart), olmazsa WUPA (HALT'taki kart)
  if (mfrc522.PICC_IsNewCardPresent() && mfrc522.PICC_ReadCardSerial()) return true;
  byte atqa[2];
  byte size = sizeof(atqa);
  if (mfrc522.PICC_WakeupA(atqa, &size) != MFRC522::StatusCode::STATUS_OK) return false;
  return mfrc522.PICC_ReadCardSerial();
}

void cmdRead() {
  if (!selectCard()) { Serial.println(F("ERR:NOCARD")); return; }
  Serial.print(F("UID:"));
  printHex(mfrc522.uid.uidByte, mfrc522.uid.size);
  Serial.print(F(" SAK:"));
  printHex(&mfrc522.uid.sak, 1);
  Serial.print(F(" TYPE:"));
  MFRC522::PICC_Type t = mfrc522.PICC_GetType(mfrc522.uid.sak);
  Serial.println(MFRC522Debug::PICC_GetTypeName(t));
  mfrc522.PICC_HaltA();
  mfrc522.PCD_StopCrypto1();
}

// Karti guc-reset: anteni kapat/ac, kart IDLE'a doner (orijinal ornekteki taze baslangic durumu).
bool selectFresh() {
  ensureInit();
  mfrc522.PCD_StopCrypto1();
  mfrc522.PCD_AntennaOff();
  delay(30);
  mfrc522.PCD_AntennaOn();
  delay(15);
  for (byte i = 0; i < 5; i++) {
    if (mfrc522.PICC_IsNewCardPresent() && mfrc522.PICC_ReadCardSerial()) return true;
    delay(10);
  }
  return selectCard();
}

void cmdWrite(const String &hex) {
  byte newUid[4];
  if (!parseHex(hex, newUid, 4) || newUid[0] == 0x88) { Serial.println(F("ERR:BADUID")); return; }
  if (!selectFresh()) { Serial.println(F("ERR:NOCARD")); return; }

  // Orijinal ornek loop()'ta surekli yeniden dener; burada da en fazla 10 deneme (gen1: yedek kapi)
  bool ok = false;
  for (byte t = 0; t < 10 && !ok; t++) {
    if (t > 0 && !selectFresh()) continue;
    ok = mfrc522Hack.MIFARE_SetUid(newUid, (byte)4, key, true);
    mfrc522.PCD_StopCrypto1();
    if (!ok) { mfrc522.PICC_HaltA(); delay(50); }
  }
  if (!ok) {  // gen2/CUID: yedek kapi yok, Key A ile dogrudan block 0 yazimi
    Serial.println(F("INFO:gen2 yolu deneniyor"));
    mfrc522.PICC_HaltA();
    delay(30);
    if (selectCard()) {
      ok = mfrc522Hack.MIFARE_SetUid(newUid, (byte)4, key, false);
      mfrc522.PCD_StopCrypto1();
    }
  }
  if (!ok) {
    mfrc522.PICC_HaltA();
    Serial.println(F("ERR:WRITE"));
    return;
  }

  // Dogrulama: karti yeniden sec, UID'yi oku
  mfrc522.PICC_HaltA();
  delay(30);
  if (!selectCard()) { Serial.println(F("ERR:VERIFY:NOCARD")); return; }
  bool same = mfrc522.uid.size == 4 && memcmp(mfrc522.uid.uidByte, newUid, 4) == 0;
  if (same) {
    Serial.print(F("OK:"));
  } else {
    Serial.print(F("ERR:VERIFY:"));
  }
  printHex(mfrc522.uid.uidByte, mfrc522.uid.size);
  Serial.println();
  mfrc522.PICC_HaltA();
  mfrc522.PCD_StopCrypto1();
}

void dumpRegs(const char *tag) {
  using R = MFRC522::PCD_Register;
  Serial.print(tag);
  Serial.print(F(" VER=")); byte v = driver.PCD_ReadRegister(R::VersionReg); printHex(&v, 1);
  Serial.print(F(" TXCTL=")); v = driver.PCD_ReadRegister(R::TxControlReg); printHex(&v, 1);
  Serial.print(F(" TXASK=")); v = driver.PCD_ReadRegister(R::TxASKReg); printHex(&v, 1);
  Serial.print(F(" MODE=")); v = driver.PCD_ReadRegister(R::ModeReg); printHex(&v, 1);
  Serial.print(F(" RFCFG=")); v = driver.PCD_ReadRegister(R::RFCfgReg); printHex(&v, 1);
  Serial.print(F(" TMODE=")); v = driver.PCD_ReadRegister(R::TModeReg); printHex(&v, 1);
  Serial.print(F(" ERR=")); v = driver.PCD_ReadRegister(R::ErrorReg); printHex(&v, 1);
  Serial.println();
}

void cmdDiag() {
  dumpRegs("A");
  byte atqa[2]; byte size = 2;
  auto s1 = mfrc522.PICC_RequestA(atqa, &size);
  Serial.print(F("REQA:")); Serial.println(MFRC522Debug::GetStatusCodeName(s1));
  dumpRegs("B");
  mfrc522.PCD_Init();
  dumpRegs("C(init sonrasi)");
  size = 2;
  s1 = mfrc522.PICC_RequestA(atqa, &size);
  Serial.print(F("REQA(init sonrasi):")); Serial.println(MFRC522Debug::GetStatusCodeName(s1));
  Serial.println(F("OK:DIAG"));
}

// Kart magic (gen1) mi? Yedek kapiyi acmayi dener, karta VERI YAZMAZ.
void cmdBackdoor() {
  bool ok = false;
  byte tries = 0;
  for (; tries < 10 && !ok; tries++) {
    if (!selectFresh()) continue;
    ok = mfrc522Hack.MIFARE_OpenUidBackdoor();
    mfrc522.PCD_StopCrypto1();
    delay(50);
  }
  Serial.print(F("INFO:tries=")); Serial.println(tries);
  Serial.println(ok ? F("OK:BACKDOOR") : F("ERR:NOBACKDOOR"));
}

void handleLine(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;
  char c = cmd[0];
  if (c == 'P') {
    Serial.println(F("PONG UIDTOOL 1"));
  } else if (c == 'R') {
    cmdRead();
  } else if (c == 'W' && cmd.length() > 2 && cmd[1] == ':') {
    cmdWrite(cmd.substring(2));
  } else if (c == 'K' && cmd.length() > 2 && cmd[1] == ':') {
    byte k[6];
    if (parseHex(cmd.substring(2), k, 6)) {
      memcpy(key.keyByte, k, 6);
      Serial.println(F("OK:KEY"));
    } else {
      Serial.println(F("ERR:BADKEY"));
    }
  } else if (c == 'G') {
    cmdBackdoor();
  } else if (c == 'V') {
    cmdDiag();
  } else if (c == 'H') {
    mfrc522.PICC_HaltA();
    mfrc522.PCD_StopCrypto1();
    Serial.println(F("OK:HALT"));
  } else {
    Serial.println(F("ERR:UNKNOWN"));
  }
}

void setup() {
  Serial.begin(115200);
  mfrc522.PCD_Init();
  setDefaultKey();
  Serial.println(F("UIDTOOL READY"));
}

void loop() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n') {
      handleLine(line);
      line = "";
    } else if (ch != '\r' && line.length() < 40) {
      line += ch;
    }
  }
}

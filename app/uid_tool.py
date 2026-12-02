"""UID Tool - NodeMCU + RC522 icin UID okuma/yazma arayuzu (uid_tool.ino ile calisir)."""
import random
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import serial
import serial.tools.list_ports

BAUD = 115200
HEX8 = re.compile(r"^[0-9A-Fa-f]{8}$")
HEX12 = re.compile(r"^[0-9A-Fa-f]{12}$")
FINAL = ("UID:", "OK:", "ERR:", "PONG")


def norm_uid(v):
    """Bosluk, ':', '-' ve 0x onekini yok sayar; buyuk harfe cevirir."""
    v = v.strip().upper()
    if v.startswith("0X"):
        v = v[2:]
    return re.sub(r"[\s:\-]", "", v)


class Device:
    """Satir tabanli seri protokol istemcisi."""

    def __init__(self, log):
        self.ser = None
        self.log = log
        self.lock = threading.Lock()

    @property
    def connected(self):
        return self.ser is not None and self.ser.is_open

    def open(self, port):
        self.ser = serial.Serial(port, BAUD, timeout=0.2)
        # ESP8266 port acilinca reset atabilir; acilis mesajini bekle.
        deadline = time.time() + 3
        while time.time() < deadline:
            ln = self.ser.readline().decode(errors="replace").strip()
            if ln:
                self.log("<< " + ln)
                if "READY" in ln:
                    break
        self.ser.reset_input_buffer()
        resp = self.command("P", 2)
        if not resp.startswith("PONG UIDTOOL"):
            self.close()
            raise RuntimeError("Cihaz yanit vermedi / uid_tool.ino yuklu degil (yanit: %r)" % resp)

    def close(self):
        if self.ser:
            try:
                self.ser.close()
            finally:
                self.ser = None

    def command(self, cmd, timeout=6):
        with self.lock:
            self.ser.reset_input_buffer()
            self.log(">> " + cmd)
            self.ser.write((cmd + "\n").encode())
            deadline = time.time() + timeout
            while time.time() < deadline:
                ln = self.ser.readline().decode(errors="replace").strip()
                if not ln:
                    continue
                self.log("<< " + ln)
                if ln.startswith(FINAL):
                    return ln
            return "ERR:TIMEOUT"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("RC522 UID Tool")
        self.geometry("620x560")
        self.minsize(560, 500)
        self.dev = Device(self.log)
        self.busy = False
        self._build()
        self.refresh_ports()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- arayuz ----------
    def _build(self):
        pad = {"padx": 8, "pady": 4}

        f = ttk.LabelFrame(self, text="Baglanti")
        f.pack(fill="x", **pad)
        self.port_var = tk.StringVar()
        self.port_cb = ttk.Combobox(f, textvariable=self.port_var, width=38, state="readonly")
        self.port_cb.grid(row=0, column=0, **pad)
        ttk.Button(f, text="Yenile", command=self.refresh_ports).grid(row=0, column=1, **pad)
        self.conn_btn = ttk.Button(f, text="Baglan", command=self.toggle_connect)
        self.conn_btn.grid(row=0, column=2, **pad)
        self.status = ttk.Label(f, text="Bagli degil", foreground="#a00")
        self.status.grid(row=0, column=3, **pad)

        r = ttk.LabelFrame(self, text="Karttaki UID")
        r.pack(fill="x", **pad)
        self.cur_var = tk.StringVar(value="-")
        ttk.Label(r, textvariable=self.cur_var, font=("Consolas", 20, "bold")).grid(row=0, column=0, **pad)
        self.info_var = tk.StringVar(value="")
        ttk.Label(r, textvariable=self.info_var).grid(row=1, column=0, sticky="w", **pad)
        self.read_btn = ttk.Button(r, text="UID Oku", command=self.do_read)
        self.read_btn.grid(row=0, column=1, **pad)
        ttk.Button(r, text="Kopyala", command=self.copy_uid).grid(row=0, column=2, **pad)

        w = ttk.LabelFrame(self, text="Yeni UID yaz (8 karakter: 0-9 ve A-F, ornek 11223344)")
        w.pack(fill="x", **pad)
        self.new_var = tk.StringVar()
        self.new_var.trace_add("write", self._on_new_change)
        # Giris kisitlamasi: sadece hex, en fazla 8 karakter (fazlasi yazilamaz / yapistirilamaz)
        vcmd = (self.register(lambda s: len(norm_uid(s)) <= 8 and re.fullmatch(r"[0-9A-F]*", norm_uid(s)) is not None
                              and len(s) <= 24), "%P")
        e = ttk.Entry(w, textvariable=self.new_var, width=14, font=("Consolas", 16),
                      validate="key", validatecommand=vcmd)
        e.grid(row=0, column=0, **pad)
        ttk.Button(w, text="Rastgele", command=self.random_uid).grid(row=0, column=1, **pad)
        self.write_btn = ttk.Button(w, text="Yaz + Dogrula", command=self.do_write)
        self.write_btn.grid(row=0, column=2, **pad)
        self.valid_lbl = ttk.Label(w, text="")
        self.valid_lbl.grid(row=0, column=3, **pad)

        self.result_var = tk.StringVar(value="")
        self.result_lbl = ttk.Label(self, textvariable=self.result_var, font=("Segoe UI", 12, "bold"))
        self.result_lbl.pack(fill="x", **pad)

        k = ttk.LabelFrame(self, text="Gelismis: Sektor 0 Key A (varsayilan FFFFFFFFFFFF)")
        k.pack(fill="x", **pad)
        self.key_var = tk.StringVar(value="FFFFFFFFFFFF")
        ttk.Entry(k, textvariable=self.key_var, width=16, font=("Consolas", 11)).grid(row=0, column=0, **pad)
        ttk.Button(k, text="Anahtari Uygula", command=self.do_key).grid(row=0, column=1, **pad)

        lf = ttk.LabelFrame(self, text="Log")
        lf.pack(fill="both", expand=True, **pad)
        self.logbox = tk.Text(lf, height=10, state="disabled", font=("Consolas", 9))
        sb = ttk.Scrollbar(lf, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.logbox.pack(fill="both", expand=True)

        self._set_enabled(False)

    def _set_enabled(self, on):
        self._link_on = on
        self.read_btn.configure(state="normal" if on else "disabled")
        self._on_new_change()  # Yaz butonu: bagli VE 8 hane gecerliyse aktif

    def log(self, msg):
        def _do():
            self.logbox.configure(state="normal")
            self.logbox.insert("end", time.strftime("%H:%M:%S ") + msg + "\n")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self.after(0, _do)

    def set_result(self, text, color):
        self.after(0, lambda: (self.result_var.set(text), self.result_lbl.configure(foreground=color)))

    # ---------- baglanti ----------
    def refresh_ports(self):
        ports = sorted(serial.tools.list_ports.comports(), key=lambda p: p.device)
        self._ports = {f"{p.device} - {p.description}": p.device for p in ports}
        names = list(self._ports)
        self.port_cb["values"] = names
        pick = next((n for n in names if n.startswith("COM3 ")), names[0] if names else "")
        self.port_var.set(pick)

    def toggle_connect(self):
        if self.dev.connected:
            self.dev.close()
            self.status.configure(text="Bagli degil", foreground="#a00")
            self.conn_btn.configure(text="Baglan")
            self._set_enabled(False)
            return
        port = self._ports.get(self.port_var.get())
        if not port:
            messagebox.showwarning("Port", "Bir COM port sec.")
            return
        self.conn_btn.configure(state="disabled")
        self.status.configure(text="Baglaniyor...", foreground="#666")

        def work():
            try:
                self.dev.open(port)
                self.after(0, lambda: self._connected(port))
            except Exception as ex:
                self.log("HATA: %s" % ex)
                self.after(0, lambda: self._conn_failed(str(ex)))
        threading.Thread(target=work, daemon=True).start()

    def _connected(self, port):
        self.status.configure(text="Bagli: " + port, foreground="#080")
        self.conn_btn.configure(text="Baglantiyi Kes", state="normal")
        self._set_enabled(True)

    def _conn_failed(self, msg):
        self.status.configure(text="Bagli degil", foreground="#a00")
        self.conn_btn.configure(state="normal")
        messagebox.showerror("Baglanti hatasi", msg)

    # ---------- islemler ----------
    def _run(self, fn):
        if self.busy:
            return
        self.busy = True
        self._set_enabled(False)

        def work():
            try:
                fn()
            except Exception as ex:
                self.log("HATA: %s" % ex)
                self.set_result("Hata: %s" % ex, "#a00")
            finally:
                self.busy = False
                self.after(0, lambda: self._set_enabled(self.dev.connected))
        threading.Thread(target=work, daemon=True).start()

    def _parse_read(self, resp):
        m = re.match(r"UID:([0-9A-F]+)(?: SAK:(\w+))?(?: TYPE:(.*))?", resp)
        if not m:
            return None
        return m.group(1), m.group(2) or "", m.group(3) or ""

    def _show_uid(self, uid, sak, typ):
        spaced = " ".join(uid[i:i + 2] for i in range(0, len(uid), 2))
        self.after(0, lambda: (self.cur_var.set(spaced),
                               self.info_var.set(f"SAK: {sak}   Tip: {typ}")))

    def do_read(self):
        def fn():
            resp = self.dev.command("R")
            p = self._parse_read(resp)
            if p:
                self._show_uid(*p)
                self.after(0, lambda u=p[0]: self.new_var.set(u))  # yeni UID alanini okunan UID ile doldur
                self.set_result("UID okundu.", "#080")
            elif resp == "ERR:NOCARD":
                self.set_result("Kart bulunamadi - karti okuyucuya yaklastir.", "#a60")
            else:
                self.set_result("Okuma hatasi: " + resp, "#a00")
        self._run(fn)

    def do_write(self):
        new = norm_uid(self.new_var.get())
        if not HEX8.match(new):
            messagebox.showwarning("UID", "UID tam 8 karakter olmali: sadece 0-9 ve A-F (ornek: 11223344).")
            return
        if new.startswith("88"):
            messagebox.showwarning("UID", "UID 88 ile baslayamaz (cascade tag, gecersiz).")
            return
        cur = self.cur_var.get().replace(" ", "")
        if not messagebox.askyesno(
                "Onay",
                f"Karttaki UID: {cur if cur != '-' else 'bilinmiyor'}\nYazilacak UID: {new}\n\n"
                "Sadece UID-degistirilebilir (magic) kartlarda calisir. Devam?"):
            return

        def fn():
            self.set_result("Yaziliyor...", "#666")
            resp = self.dev.command("W:" + new, 10)
            if resp.startswith("ERR:NOCARD"):
                self.set_result("Kart bulunamadi.", "#a60")
                return
            if resp == "ERR:WRITE":
                self.set_result("Yazma BASARISIZ: kart UID-degistirilebilir degil veya Key A yanlis "
                                "(logdaki kutuphane mesajina bak).", "#a00")
                return
            if resp == "ERR:BADUID":
                self.set_result("Gecersiz UID.", "#a00")
                return
            # Bagimsiz ikinci okuma (PC tarafi dogrulama)
            time.sleep(0.2)
            chk = self.dev.command("R")
            p = self._parse_read(chk)
            if p:
                self._show_uid(*p)
            if p and p[0] == new:
                self.set_result(f"BASARILI: UID {new} yazildi ve dogrulandi.", "#080")
            elif p:
                self.set_result(f"DOGRULAMA HATASI: yazilan {new}, okunan {p[0]}", "#a00")
            else:
                self.set_result(f"Yazildi ({resp}) ama tekrar okunamadi: {chk}", "#a60")
        self._run(fn)

    def do_key(self):
        k = self.key_var.get().strip().upper()
        if not HEX12.match(k):
            messagebox.showwarning("Key", "Key A 12 hex hane olmali.")
            return
        if not self.dev.connected:
            messagebox.showinfo("Key", "Once baglan.")
            return
        self._run(lambda: self.set_result(
            "Key uygulandi." if self.dev.command("K:" + k) == "OK:KEY" else "Key hatasi.", "#080"))

    # ---------- yardimcilar ----------
    def _on_new_change(self, *_):
        v = norm_uid(self.new_var.get())
        ok = bool(HEX8.match(v)) and not v.startswith("88")
        on = ok and getattr(self, "_link_on", False)
        self.write_btn.state(["!disabled"] if on else ["disabled"])  # 8 hane tamamlanmadan Yaz pasif
        if not v:
            self.valid_lbl.configure(text="")
        elif ok:
            self.valid_lbl.configure(text="gecerli", foreground="#080")
        elif len(v) < 8:
            self.valid_lbl.configure(text=f"{len(v)}/8", foreground="#a60")
        else:
            self.valid_lbl.configure(text="gecersiz (88 ile baslayamaz)", foreground="#a00")

    def random_uid(self):
        b = [random.randint(0, 255) for _ in range(4)]
        while b[0] == 0x88:
            b[0] = random.randint(0, 255)
        self.new_var.set("".join("%02X" % x for x in b))

    def copy_uid(self):
        v = self.cur_var.get().replace(" ", "")
        if v != "-":
            self.clipboard_clear()
            self.clipboard_append(v)

    def on_close(self):
        self.dev.close()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()

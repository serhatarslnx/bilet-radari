"""Geçici tanı: gizli değer tanımlı mı? Değer yazdırılmaz."""
import os
for n in ("SCRAPPA_KEY", "GOOGLEFLI", "GOOGLE_FLI", "GOOGLEFLIGHTS", "SCRAPPA"):
    v = os.environ.get("S_" + n, "")
    print(">>>", n, "var" if v else "yok", "| şifreli site verisine benziyor" if v.startswith("eyJpdiI6") else "")

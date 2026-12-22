import pefile, os
from PyInstaller.archive.readers import CArchiveReader as R
old, new = R("antes/dist/Cronometro.exe"), R("dist/Cronometro.exe")
base = lambda n: os.path.basename(n.replace("\\", "/")).lower()
gone = {base(n) for n in old.toc} - {base(n) for n in new.toc}
print("MEDIDA fuera:", len(gone), sorted(n for n in gone if not n.endswith(".qm")))
bad = []
for n in new.toc:
    if n.lower().endswith((".dll", ".pyd")):
        pe = pefile.PE(data=new.extract(n))
        for kind in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            for e in getattr(pe, kind, []):
                if e.dll.decode().lower() in gone:
                    bad.append((n, e.dll.decode()))
print("MEDIDA faltan:", bad)
print("MEDIDA MB desempacados:", *(round(sum(v[2] for v in r.toc.values()) / 1e6, 1) for r in (old, new)))
raise SystemExit(bool(bad))

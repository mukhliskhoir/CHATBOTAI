# Koreksi skrip matriks 60b: gizi & hematologi ternyata ADA di KB (bukan NOT_IN_KB)
import io
p = 'scripts/matriks_spesialis_60b_20261007.py'
s = io.open(p, encoding='utf-8').read()
old = '''    NOT_IN_KB = ["prostodonsia", "bedah plastik", "anestesi", "radiologi", "patologi klinik",
                 "kedokteran forensik", "gizi", "geriatri", "reproduksi", "hipertensi",
                 "infertilitas", "hematologi"]'''
new = '''    NOT_IN_KB = ["prostodonsia", "bedah plastik", "anestesi", "radiologi", "patologi klinik",
                 "kedokteran forensik", "nutrisi", "reproduksi", "hipertensi",
                 "infertilitas"]
    cases.append(("jadwal dokter gizi", "Klinik Gizi", False))
    cases.append(("jadwal dokter hematologi", "Klinik Hematologi Onkologi", False))'''
assert old in s, "anchor"
s = s.replace(old, new, 1)
io.open(p, 'w', encoding='utf-8', newline='').write(s)
print("OK: gizi/hematologi jadi kasus positif")

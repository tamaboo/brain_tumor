"""Ringkasan waktu proses dari response_times.csv (jalankan dari folder proyek).
    py -3.11 hitung_response_time.py
Pengukuran pertama dibuang karena termasuk pemanasan model (warm-up)."""
import pandas as pd

df = pd.read_csv("response_times.csv")
s = df["seconds"].iloc[1:]
print(f"Jumlah citra diukur : {len(s)} (1 pengukuran warm-up dibuang: {df['seconds'].iloc[0]:.2f} s)")
print(f"Rata-rata           : {s.mean():.2f} s")
print(f"Simpangan baku      : {s.std():.2f} s")
print(f"Minimum / maksimum  : {s.min():.2f} s / {s.max():.2f} s")
print("\nRata-rata per kelas prediksi:")
print(df.iloc[1:].groupby("predicted_class")["seconds"].agg(["count", "mean"]).round(2))
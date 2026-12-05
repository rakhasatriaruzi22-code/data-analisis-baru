# Ranara Analytics

Dashboard Streamlit untuk analisis penjualan minuman Kedai Kopi Ranara menggunakan FP-Growth dan Weighted Support.

## File yang harus ada di root repository

```text
ranara-analytics/
├── app.py
├── fpgrowth_ws.py
├── requirements.txt
├── data_ranara_bersih.xlsx
└── README.md
```

## Menjalankan di laptop

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Deploy ke Streamlit Community Cloud

- Repository: repository GitHub yang berisi semua file di atas.
- Branch: `main`.
- Main file path: `app.py`.

Aplikasi membaca `data_ranara_bersih.xlsx` secara otomatis dari root repository. Tidak ada upload file Excel berulang di dashboard. Jika data berubah, ganti file tersebut di GitHub dengan nama yang sama, lalu commit perubahan.

## Catatan metodologis

Satu baris tanggal dalam dataset harian digunakan sebagai satu transaksi/pengamatan. Dengan demikian, pola asosiasi mengukur produk yang sama-sama terjual dalam satu hari, bukan pembelian bersama dalam satu nota oleh pelanggan yang sama.

Metode yang tersedia:
- FP-Growth Biasa (bobot setiap hari = 1)
- Weighted Support (Total Unit), bobot hari = total unit terjual pada hari tersebut
- Weighted Support (Bobot Produk), bobot hari = rata-rata bobot relatif produk yang terjual pada hari tersebut

Batas maksimum panjang itemset dapat diatur pada sidebar agar perhitungan tetap terkendali.

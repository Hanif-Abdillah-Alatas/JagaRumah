# JagaRumah — Optimized

## Deskripsi
JagaRumah merupakan pengembangan dari versi baseline dengan optimasi pada backend FastAPI dan dashboard untuk meningkatkan efisiensi komunikasi serta pemrosesan tampilan.

## Optimasi `main.py`
Beberapa perubahan yang diterapkan:
- **GZip Compression:** Mengompresi respons HTTP untuk mengurangi ukuran transfer data.
- **Image Caching:** Menyimpan cache gambar agar browser tidak perlu mengunduh ulang gambar yang sama.
- **Dashboard Rendering:** Menghindari rendering ulang gambar ketika tidak ada perubahan.
- **Event Management:** Membatasi data dashboard menjadi 50 event terbaru agar respons API lebih ringan.

## Cara Kerja
Alur utama tetap sama seperti baseline, yaitu menerima event IoT, mengambil gambar ESP32-CAM, menjalankan deteksi YOLO, dan menampilkan hasil pada dashboard.

Perbedaannya terletak pada optimasi pengiriman respons, pengelolaan gambar, dan pembaruan tampilan dashboard.

## Tujuan
Meningkatkan efisiensi aplikasi dan membandingkan performa sebelum serta sesudah optimasi menggunakan k6 dan Apache JMeter.

## Teknologi
Python, FastAPI, Starlette GZipMiddleware, Ultralytics YOLO, OpenCV, ESP8266, ESP32-CAM, HTTP, k6, dan Apache JMeter.

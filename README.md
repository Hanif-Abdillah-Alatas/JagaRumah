# JagaRumah — Baseline

## Deskripsi
JagaRumah adalah sistem keamanan rumah berbasis IoT dan AI yang menggunakan ESP8266, sensor laser dan LDR, ESP32-CAM, FastAPI, serta YOLO untuk mendeteksi gangguan dan objek di sekitar rumah.

## Cara Kerja
1. ESP8266 mendeteksi terputusnya sinar laser melalui sensor LDR.
2. ESP8266 mengirimkan event ke server menggunakan HTTP POST.
3. FastAPI menerima event dan meminta gambar dari ESP32-CAM.
4. Gambar diproses menggunakan YOLO untuk mendeteksi objek.
5. Hasil deteksi dan riwayat kejadian ditampilkan pada dashboard.

## Implementasi `main.py`
Versi baseline menjalankan fungsi utama sistem, yaitu:
- Menerima event dari perangkat IoT.
- Mengambil gambar dari ESP32-CAM.
- Menjalankan deteksi objek menggunakan YOLO.
- Menyimpan riwayat event dan gambar.
- Menampilkan hasil melalui dashboard.

Versi ini digunakan sebagai acuan pengujian performa sebelum optimasi.

## Teknologi
Python, FastAPI, Ultralytics YOLO, OpenCV, ESP8266, ESP32-CAM, dan HTTP.

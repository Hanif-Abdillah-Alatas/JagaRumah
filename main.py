from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from threading import Lock
from ultralytics import YOLO
import urllib.request
import cv2

app = FastAPI(
    title="JagaRumah API",
    description="Backend sistem keamanan rumah berbasis IoT dan AI",
    version="2.0.0"
)

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

MODEL_PATH = Path("best.pt")
CAMERA_URL = "http://192.168.184.44/capture"
CAMERA_TIMEOUT = 15

MAX_EVENTS = 100
events = []

model = None
model_lock = Lock()
inference_lock = Lock()
events_lock = Lock()


class EventData(BaseModel):
    device_id: str
    event: str
    status: str


def get_model():
    global model

    with model_lock:
        if model is None:
            if not MODEL_PATH.is_file():
                raise FileNotFoundError(
                    f"Model tidak ditemukan: {MODEL_PATH.resolve()}"
                )

            model = YOLO(str(MODEL_PATH))

            print("Model YOLO berhasil dimuat")
            print("Kelas model:", model.names)

    return model


def capture_camera():
    print("Menghubungi ESP32-CAM...")

    request = urllib.request.Request(
        CAMERA_URL,
        headers={"Connection": "close"}
    )

    with urllib.request.urlopen(
        request,
        timeout=CAMERA_TIMEOUT
    ) as response:

        content_type = response.headers.get("Content-Type", "")

        if "image/jpeg" not in content_type.lower():
            raise ValueError("ESP32-CAM tidak mengirim JPEG")

        image_data = response.read()

    if not image_data.startswith(b"\xff\xd8\xff"):
        raise ValueError("Format JPEG tidak valid")

    filename = f"{uuid4().hex}.jpg"
    filepath = UPLOAD_DIR / filename

    filepath.write_bytes(image_data)

    print("Foto tersimpan:", filename)

    return filename


def detect_objects(image_path):
    ai_model = get_model()

    with inference_lock:
        results = ai_model.predict(
            source=str(image_path),
            imgsz=640,
            conf=0.25,
            verbose=False
        )

    result = results[0]
    detections = []

    if result.boxes is not None:
        for box in result.boxes:
            class_id = int(box.cls[0].item())
            confidence = float(box.conf[0].item())

            class_name = result.names[class_id]

            coordinates = [
                round(float(value), 2)
                for value in box.xyxy[0].tolist()
            ]

            detections.append({
                "class_id": class_id,
                "class": class_name,
                "confidence": round(confidence, 4),
                "bbox": coordinates
            })

    annotated_image = result.plot()

    annotated_filename = f"{uuid4().hex}_detected.jpg"
    annotated_path = UPLOAD_DIR / annotated_filename

    if not cv2.imwrite(str(annotated_path), annotated_image):
        raise ValueError("Gagal menyimpan foto hasil deteksi")

    return detections, annotated_filename


def update_event(event_id, updates):
    with events_lock:
        for item in events:
            if item["id"] == event_id:
                item.update(updates)
                return


def process_camera_and_ai(event_id):
    try:
        image_filename = capture_camera()
        image_path = UPLOAD_DIR / image_filename

        update_event(event_id, {
            "camera_status": "success",
            "image": image_filename,
            "image_url": f"/api/images/{image_filename}",
            "ai_status": "processing"
        })

        print("Memulai deteksi AI...")

        detections, annotated_filename = detect_objects(image_path)

        update_event(event_id, {
            "ai_status": "completed",
            "detections": detections,
            "annotated_image": annotated_filename,
            "annotated_url": f"/api/images/{annotated_filename}",
            "detection_count": len(detections)
        })

        print("Deteksi AI selesai")
        print("Jumlah objek:", len(detections))

        for detection in detections:
            print(
                detection["class"],
                detection["confidence"]
            )

    except Exception as e:
        print("Proses kamera/AI gagal:", str(e))

        updates = {
            "ai_status": "failed",
            "ai_error": str(e)
        }

        with events_lock:
            for item in events:
                if item["id"] == event_id:
                    if item["camera_status"] == "pending":
                        updates["camera_status"] = "failed"
                        updates["camera_error"] = str(e)
                    break

        update_event(event_id, updates)


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD_HTML


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "system": "JagaRumah",
        "ai_model": MODEL_PATH.is_file()
    }


@app.get("/api/dashboard")
def dashboard_data():
    with events_lock:
        current_events = [dict(item) for item in events]

    danger_count = sum(
        1 for item in current_events
        if item["event"] == "LASER_INTERRUPTED"
    )

    return {
        "status": "online",
        "total_events": len(current_events),
        "danger_events": danger_count,
        "latest_event": current_events[0] if current_events else None,
        "events": current_events
    }


@app.post("/api/events")
def receive_event(
    data: EventData,
    background_tasks: BackgroundTasks
):
    waktu = datetime.now().isoformat()
    event_id = uuid4().hex

    print("\n========== EVENT JAGARUMAH ==========")
    print("Device ID :", data.device_id)
    print("Event     :", data.event)
    print("Status    :", data.status)
    print("Waktu     :", waktu)

    is_danger = data.event == "LASER_INTERRUPTED"

    record = {
        "id": event_id,
        "device_id": data.device_id,
        "event": data.event,
        "status": data.status,
        "timestamp": waktu,
        "camera_status": "pending" if is_danger else "not_requested",
        "image": None,
        "image_url": None,
        "camera_error": None,
        "ai_status": "waiting" if is_danger else "not_requested",
        "ai_error": None,
        "detections": [],
        "detection_count": 0,
        "annotated_image": None,
        "annotated_url": None
    }

    with events_lock:
        events.insert(0, record)
        del events[MAX_EVENTS:]

    if is_danger:
        background_tasks.add_task(
            process_camera_and_ai,
            event_id
        )

    print("Event berhasil diterima")
    print("=====================================")

    return {
        "success": True,
        "message": "Event received",
        **record
    }


@app.post("/api/upload")
async def upload_image(file: UploadFile = File(...)):
    if file.content_type != "image/jpeg":
        raise HTTPException(
            status_code=400,
            detail="Only JPEG images are allowed"
        )

    content = await file.read()

    if not content or not content.startswith(b"\xff\xd8\xff"):
        raise HTTPException(
            status_code=400,
            detail="Invalid JPEG file"
        )

    filename = f"{uuid4().hex}.jpg"
    filepath = UPLOAD_DIR / filename

    filepath.write_bytes(content)

    return {
        "success": True,
        "filename": filename,
        "image_url": f"/api/images/{filename}"
    }


@app.get("/api/images/{filename}")
def get_image(filename: str):
    if Path(filename).name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    filepath = UPLOAD_DIR / filename

    if not filepath.is_file():
        raise HTTPException(
            status_code=404,
            detail="Image not found"
        )

    return FileResponse(
        filepath,
        media_type="image/jpeg"
    )


DASHBOARD_HTML = r"""
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>JagaRumah Dashboard</title>

<style>
* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}

body {
    font-family: Arial, sans-serif;
    background: #0f172a;
    color: #e2e8f0;
}

.container {
    max-width: 1200px;
    margin: auto;
    padding: 30px 20px;
}

header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 30px;
    gap: 15px;
}

.logo {
    font-size: 25px;
    font-weight: bold;
    color: #38bdf8;
}

.subtitle {
    color: #94a3b8;
    font-size: 13px;
    margin-top: 6px;
}

.connection {
    background: #064e3b;
    color: #6ee7b7;
    padding: 10px 15px;
    border-radius: 20px;
    font-size: 13px;
}

.grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 18px;
    margin-bottom: 20px;
}

.card {
    background: #1e293b;
    border: 1px solid #334155;
    border-radius: 12px;
    padding: 22px;
}

.card-title {
    color: #94a3b8;
    font-size: 14px;
    margin-bottom: 14px;
}

.number {
    font-size: 32px;
    font-weight: bold;
}

.safe {
    color: #34d399;
}

.danger {
    color: #fb7185;
}

.status-box {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 15px;
}

.status-label {
    font-size: 25px;
    font-weight: bold;
}

.status-description {
    color: #94a3b8;
    font-size: 13px;
    margin-top: 7px;
}

.badge {
    padding: 8px 13px;
    border-radius: 20px;
    font-size: 12px;
    font-weight: bold;
    display: inline-block;
}

.badge-safe {
    background: #064e3b;
    color: #6ee7b7;
}

.badge-danger {
    background: #7f1d1d;
    color: #fda4af;
}

.badge-neutral {
    background: #334155;
    color: #cbd5e1;
}

.section-title {
    font-size: 18px;
    margin-bottom: 18px;
}

.table-wrapper {
    overflow-x: auto;
}

table {
    width: 100%;
    border-collapse: collapse;
    min-width: 400px;
}

th, td {
    padding: 14px 12px;
    text-align: left;
    border-bottom: 1px solid #334155;
    font-size: 13px;
}

th {
    color: #94a3b8;
    font-weight: normal;
}

.image-container {
    margin-top: 20px;
}

.latest-image {
    width: 100%;
    max-height: 420px;
    object-fit: contain;
    background: #0f172a;
    border-radius: 10px;
    margin-top: 15px;
}

.no-image {
    background: #0f172a;
    border: 1px dashed #475569;
    border-radius: 10px;
    padding: 55px 15px;
    text-align: center;
    color: #94a3b8;
    margin-top: 15px;
}

.ai-info {
    margin-top: 20px;
    padding: 15px;
    background: #0f172a;
    border-radius: 10px;
}

.ai-status {
    font-size: 13px;
    color: #38bdf8;
    margin-bottom: 15px;
}

footer {
    text-align: center;
    color: #64748b;
    font-size: 12px;
    margin-top: 30px;
}

@media (max-width: 650px) {
    .container {
        padding: 20px 14px;
    }

    header {
        align-items: flex-start;
        flex-direction: column;
    }

    .grid {
        grid-template-columns: 1fr;
    }

    .status-label {
        font-size: 21px;
    }
}
</style>
</head>

<body>
<div class="container">

<header>
    <div>
        <div class="logo">JAGARUMAH</div>
        <div class="subtitle">IoT Home Security Monitoring System</div>
    </div>

    <div class="connection" id="connection">
        Menghubungkan...
    </div>
</header>

<div class="grid">
    <div class="card">
        <div class="card-title">Total Aktivitas</div>
        <div class="number" id="totalEvents">0</div>
    </div>

    <div class="card">
        <div class="card-title">Deteksi Bahaya</div>
        <div class="number danger" id="dangerEvents">0</div>
    </div>
</div>

<div class="card" style="margin-bottom:20px">
    <div class="status-box">
        <div>
            <div class="card-title">Status Keamanan Rumah</div>

            <div class="status-label safe" id="securityStatus">
                AMAN
            </div>

            <div class="status-description" id="securityDescription">
                Belum ada gangguan terdeteksi
            </div>
        </div>

        <div class="badge badge-safe" id="securityBadge">
            NORMAL
        </div>
    </div>
</div>

<div class="card" style="margin-bottom:20px">
    <div class="section-title">Riwayat Aktivitas</div>

    <div class="table-wrapper">
        <table>
            <thead>
                <tr>
                    <th>Waktu</th>
                    <th>Perangkat</th>
                    <th>Aktivitas</th>
                    <th>Status</th>
                    <th>Kamera</th>
                    <th>AI</th>
                </tr>
            </thead>

            <tbody id="eventTable">
                <tr>
                    <td colspan="6">Belum ada aktivitas</td>
                </tr>
            </tbody>
        </table>
    </div>
</div>

<div class="card image-container">
    <div class="section-title">Foto dan Hasil Deteksi AI</div>

    <div id="imageArea">
        <div class="no-image">
            Belum ada foto yang diterima
        </div>
    </div>
</div>

<footer>
    JagaRumah IoT Security System &copy; 2026
    <br><br>
    Pembaruan terakhir: <span id="lastUpdate">-</span>
</footer>

</div>

<script>
function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, function(char) {
        return {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        }[char];
    });
}

function formatTime(value) {
    if (!value) return "-";

    return new Date(value).toLocaleString("id-ID", {
        dateStyle: "short",
        timeStyle: "medium"
    });
}

async function loadDashboard() {
    try {
        const response = await fetch("/api/dashboard");

        if (!response.ok) {
            throw new Error("API tidak tersedia");
        }

        const data = await response.json();

        document.getElementById("connection").textContent =
            "● System Online";

        document.getElementById("totalEvents").textContent =
            data.total_events;

        document.getElementById("dangerEvents").textContent =
            data.danger_events;

        const latest = data.latest_event;
        const status = document.getElementById("securityStatus");
        const badge = document.getElementById("securityBadge");
        const description = document.getElementById("securityDescription");

        if (latest && latest.event === "LASER_INTERRUPTED") {
            status.textContent = "BAHAYA";
            status.className = "status-label danger";

            badge.textContent = "LASER TERPUTUS";
            badge.className = "badge badge-danger";

            description.textContent =
                "Gangguan terdeteksi pada " +
                formatTime(latest.timestamp);

        } else {
            status.textContent = "AMAN";
            status.className = "status-label safe";

            badge.textContent = "NORMAL";
            badge.className = "badge badge-safe";

            description.textContent =
                "Tidak ada gangguan laser pada aktivitas terakhir";
        }

        const table = document.getElementById("eventTable");

        if (data.events.length === 0) {
            table.innerHTML =
                '<tr><td colspan="6">Belum ada aktivitas</td></tr>';

        } else {
            table.innerHTML = data.events.map(event => {
                const danger = event.event === "LASER_INTERRUPTED";

                const eventName = danger
                    ? "Laser Terputus"
                    : event.event === "LASER_RESTORED"
                    ? "Laser Kembali Normal"
                    : event.event;

                const camera = event.camera_status === "success"
                    ? "Berhasil"
                    : event.camera_status === "failed"
                    ? "Gagal"
                    : event.camera_status === "pending"
                    ? "Memproses"
                    : "-";

                const ai = event.ai_status === "completed"
                    ? "Selesai"
                    : event.ai_status === "processing"
                    ? "Memproses"
                    : event.ai_status === "failed"
                    ? "Gagal"
                    : event.ai_status === "waiting"
                    ? "Menunggu"
                    : "-";

                return `
                    <tr>
                        <td>${escapeHTML(formatTime(event.timestamp))}</td>
                        <td>${escapeHTML(event.device_id)}</td>
                        <td>${escapeHTML(eventName)}</td>
                        <td>
                            <span class="badge ${
                                danger ? "badge-danger" : "badge-safe"
                            }">
                                ${escapeHTML(event.status)}
                            </span>
                        </td>
                        <td>${escapeHTML(camera)}</td>
                        <td>${escapeHTML(ai)}</td>
                    </tr>
                `;
            }).join("");
        }

        const latestImage = data.events.find(event => event.image_url);
        const imageArea = document.getElementById("imageArea");

        if (latestImage) {
            const displayImage =
                latestImage.annotated_url || latestImage.image_url;

            let detectionHTML = "";

            if (latestImage.ai_status === "completed") {
                if (latestImage.detections.length > 0) {
                    detectionHTML = latestImage.detections.map(item => `
                        <tr>
                            <td>${escapeHTML(item.class)}</td>
                            <td>${(item.confidence * 100).toFixed(1)}%</td>
                        </tr>
                    `).join("");

                } else {
                    detectionHTML = `
                        <tr>
                            <td colspan="2">Tidak ada objek terdeteksi</td>
                        </tr>
                    `;
                }
            }

            let aiStatus = "Menunggu pemrosesan";

            if (latestImage.ai_status === "processing") {
                aiStatus = "AI sedang menganalisis foto...";
            } else if (latestImage.ai_status === "completed") {
                aiStatus = "Analisis selesai";
            } else if (latestImage.ai_status === "failed") {
                aiStatus = "Analisis gagal";
            }

            imageArea.innerHTML = `
                <div class="subtitle">
                    ${escapeHTML(formatTime(latestImage.timestamp))}
                </div>

                <img class="latest-image"
                     src="${escapeHTML(displayImage)}"
                     alt="Foto hasil deteksi JagaRumah">

                <div class="ai-info">
                    <div class="card-title">Status Analisis AI</div>
                    <div class="ai-status">
                        ${escapeHTML(aiStatus)}
                    </div>

                    ${
                        latestImage.ai_status === "completed" ? `
                            <div class="card-title">Hasil Deteksi Objek</div>

                            <div class="table-wrapper">
                                <table>
                                    <thead>
                                        <tr>
                                            <th>Objek</th>
                                            <th>Confidence</th>
                                        </tr>
                                    </thead>

                                    <tbody>
                                        ${detectionHTML}
                                    </tbody>
                                </table>
                            </div>

                            <div class="subtitle">
                                Total objek terdeteksi:
                                ${latestImage.detection_count}
                            </div>
                        ` : ""
                    }

                    ${
                        latestImage.ai_status === "failed" ? `
                            <div class="subtitle">
                                ${escapeHTML(latestImage.ai_error || "Terjadi kesalahan")}
                            </div>
                        ` : ""
                    }

                    <div style="margin-top:15px">
                        <a href="${escapeHTML(latestImage.image_url)}"
                           target="_blank"
                           style="color:#38bdf8">
                            Lihat foto asli
                        </a>
                    </div>
                </div>
            `;

        } else {
            imageArea.innerHTML = `
                <div class="no-image">
                    Belum ada foto yang diterima
                </div>
            `;
        }

        document.getElementById("lastUpdate").textContent =
            new Date().toLocaleTimeString("id-ID");

    } catch (error) {
        document.getElementById("connection").textContent =
            "● System Offline";

        console.error("Dashboard error:", error);
    }
}

loadDashboard();
setInterval(loadDashboard, 3000);
</script>

</body>
</html>
"""
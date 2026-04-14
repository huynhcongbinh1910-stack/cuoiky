import os
import cv2
import pytesseract
import sqlite3
import re
import numpy as np
from flask import Flask, request, render_template, jsonify

# 🔥 Cấu hình đường dẫn Tesseract
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

app = Flask(__name__)
UPLOAD_FOLDER = "uploads"
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# ===== DATABASE =====
def init_db():
    conn = sqlite3.connect("database.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_no TEXT,
            date TEXT,
            total TEXT
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ===== TIỀN XỬ LÝ (FIX LỖI PHÔNG & NỀN TỐI) =====
def preprocess_image(path):
    img = cv2.imread(path)
    if img is None: return None

    # 1. Phóng to ảnh gấp 2 lần (Giúp Tesseract đọc dấu tiếng Việt tốt hơn)
    img = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)

    # 2. Chuyển sang ảnh xám
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 3. Xử lý nền tối: Nếu độ sáng trung bình thấp (<120), đảo ngược màu
    if np.mean(gray) < 120:
        gray = cv2.bitwise_not(gray)

    # 4. Tăng độ tương phản & khử nhiễu
    gray = cv2.medianBlur(gray, 3)
    thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    
    return thresh

# ===== OCR ENGINE =====
def ocr_core(img):
    # Cấu hình: vie (Tiếng Việt), psm 4 (Tốt cho dạng bảng/danh sách)
    custom_config = r'--oem 3 --psm 4 -l vie+eng'
    return pytesseract.image_to_string(img, config=custom_config)

# ===== TRÍCH XUẤT DỮ LIỆU (REGEX MỚI) =====
def parse_invoice(text):
    def find(patterns):
        for p in patterns:
            match = re.search(p, text, re.IGNORECASE | re.MULTILINE)
            if match:
                return match.group(1).strip()
        return "N/A"

    # Regex linh hoạt cho nhiều loại bill
    patterns_name = [
        r'(?:Cua hang|Cửa hàng|Tên quán|Store):\s*(.*)',
        r'(?:Mã đơn|Invoice No):\s*([A-Z0-9]+)',
        r'^([^\n]+)' # Lấy dòng đầu tiên nếu không khớp gì cả
    ]
    patterns_date = [
        r'(\d{2}/\d{2}/\d{4})',
        r'Ngay:?\s*(\d{2}/\d{2}/\d{2,4})'
    ]
    patterns_total = [
        r'(?:TỔNG THANH TOÁN|Tong tien|Tổng tiền|Total|Thành tiền):?\s*([\d\.,]+)',
        r'Cộng:?\s*([\d\.,]+)'
    ]

    return {
        "invoice_no": find(patterns_name),
        "date": find(patterns_date),
        "total": find(patterns_total)
    }

# ===== ROUTES =====
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/upload", methods=["POST"])
def upload_file():
    file = request.files.get("file")
    if not file: return jsonify({"error": "No file"}), 400

    path = os.path.join(UPLOAD_FOLDER, file.filename)
    file.save(path)

    # Thực thi pipeline
    processed_img = preprocess_image(path)
    raw_text = ocr_core(processed_img)
    data = parse_invoice(raw_text)

    # Lưu DB
    conn = sqlite3.connect("database.db")
    cur = conn.cursor()
    cur.execute("INSERT INTO invoices (invoice_no, date, total) VALUES (?, ?, ?)",
                (data["invoice_no"], data["date"], data["total"]))
    conn.commit()
    conn.close()

    return jsonify({"text": raw_text, "data": data})

@app.route("/history")
def get_history():
    conn = sqlite3.connect("database.db")
    cur = conn.cursor()
    cur.execute("SELECT * FROM invoices ORDER BY id DESC")
    rows = cur.fetchall()
    conn.close()
    return jsonify(rows)

if __name__ == "__main__":
    app.run(debug=True)
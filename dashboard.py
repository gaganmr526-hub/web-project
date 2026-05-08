from flask import Flask, render_template, request, redirect, jsonify
import sqlite3
import pandas as pd
import plotly
import plotly.express as px
import plotly.graph_objs as go
import json
import random
import csv
import cv2
import numpy as np
import base64
import io
from datetime import datetime
import os
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
UPLOAD_FOLDER = 'uploaded_images'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp'}

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

DB_NAME = "inspection.db"

# Image Analysis Function
def analyze_image_for_defects(image_array):
    """Analyze image and detect potential defects"""
    try:
        # Convert to grayscale
        gray = cv2.cvtColor(image_array, cv2.COLOR_BGR2GRAY)
        
        # Calculate image quality metrics
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()  # Sharpness
        brightness = np.mean(gray)  # Brightness
        contrast = np.std(gray)  # Contrast
        
        # Detect edges (potential defects)
        edges = cv2.Canny(gray, 100, 200)
        edge_count = np.count_nonzero(edges)
        
        # Analyze colors (detect scratches, discoloration)
        hsv = cv2.cvtColor(image_array, cv2.COLOR_BGR2HSV)
        lower_defect = np.array([0, 0, 0])
        upper_defect = np.array([180, 255, 50])  # Dark areas (scratches)
        defect_mask = cv2.inRange(hsv, lower_defect, upper_defect)
        defect_pixels = np.count_nonzero(defect_mask)
        defect_percentage = (defect_pixels / defect_mask.size) * 100
        
        # Determine defect category
        defect_category = None
        severity = "PASS"
        
        if defect_percentage > 15:
            defect_category = "critical"
            severity = "FAIL - Critical"
        elif defect_percentage > 8:
            defect_category = "major"
            severity = "FAIL - Major"
        elif defect_percentage > 3:
            defect_category = "minor"
            severity = "FAIL - Minor"
        elif laplacian_var < 50:
            defect_category = "minor"
            severity = "FAIL - Blurry"
        elif brightness < 50 or brightness > 200:
            defect_category = "minor"
            severity = "FAIL - Lighting"
        else:
            severity = "PASS"
        
        return {
            "severity": severity,
            "defect_category": defect_category,
            "defect_percentage": round(defect_percentage, 2),
            "sharpness": round(laplacian_var, 2),
            "brightness": round(brightness, 2),
            "contrast": round(contrast, 2),
            "edge_count": edge_count
        }
    except Exception as e:
        return {
            "severity": "ERROR",
            "defect_category": None,
            "error": str(e)
        }

# QualityInspection class
class QualityInspection:
    def __init__(self, product_name, batch_size, sample_size, aql_limits, db_name="inspection.db"):
        self.product_name = product_name
        self.batch_size = batch_size
        self.sample_size = sample_size
        self.aql_limits = aql_limits
        self.checklist = {}
        self.results = []
        self.defects = {"critical": 0, "major": 0, "minor": 0}
        self.db_name = db_name
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS inspections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT,
                item TEXT,
                measured TEXT,
                expected TEXT,
                tolerance REAL,
                status TEXT,
                defect_category TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS defect_summary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT,
                critical INTEGER,
                major INTEGER,
                minor INTEGER,
                decision TEXT
            )
        """)
        conn.commit()
        conn.close()

    def add_check(self, item, expected, tolerance=0):
        self.checklist[item] = (expected, tolerance)

    def inspect_item(self, item, measured, defect_category=None):
        expected, tolerance = self.checklist[item]
        if isinstance(expected, (int, float)):
            status = abs(measured - expected) <= tolerance
        else:
            status = measured == expected

        if not status and defect_category:
            self.defects[defect_category] += 1

        self.results.append((item, measured, expected, tolerance, status, defect_category))

    def batch_sampling(self):
        sampled_items = random.sample(range(1, self.batch_size+1), self.sample_size)
        return sampled_items

    def batch_acceptance(self):
        for category, limit in self.aql_limits.items():
            if self.defects[category] > limit:
                return False
        return True

    def save_to_db(self):
        conn = sqlite3.connect(self.db_name)
        cursor = conn.cursor()
        for item, measured, expected, tol, status, defect in self.results:
            cursor.execute("""
                INSERT INTO inspections (product_name, item, measured, expected, tolerance, status, defect_category)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (self.product_name, item, str(measured), str(expected), tol, "PASS" if status else "FAIL", defect))

        decision = "ACCEPT" if self.batch_acceptance() else "REJECT"
        cursor.execute("""
            INSERT INTO defect_summary (product_name, critical, major, minor, decision)
            VALUES (?, ?, ?, ?, ?)
        """, (self.product_name, self.defects["critical"], self.defects["major"], self.defects["minor"], decision))

        conn.commit()
        conn.close()
        return decision

def get_data():
    conn = sqlite3.connect(DB_NAME)
    inspections = pd.read_sql_query("SELECT * FROM inspections", conn)
    defects = pd.read_sql_query("SELECT * FROM defect_summary", conn)
    conn.close()
    return inspections, defects

@app.route("/")
def dashboard():
    inspections, defects = get_data()

    # Line chart: defect trends
    defect_trends = defects.groupby("product_name")[["critical","major","minor"]].sum().reset_index()
    # Convert pandas int64 to Python int
    defect_trends["critical"] = defect_trends["critical"].astype(int)
    defect_trends["major"] = defect_trends["major"].astype(int)
    defect_trends["minor"] = defect_trends["minor"].astype(int)
    
    fig_line = go.Figure()
    for col, color in zip(["critical","major","minor"], ["red","orange","green"]):
        fig_line.add_trace(go.Scatter(
            x=defect_trends["product_name"].tolist(), 
            y=defect_trends[col].tolist(),
            mode="lines+markers", 
            name=col.capitalize(), 
            line=dict(color=color)
        ))
    line_json = json.dumps(fig_line, cls=plotly.utils.PlotlyJSONEncoder)

    # Bar chart: acceptance vs rejection
    decision_counts = defects["decision"].value_counts()
    fig_bar = px.bar(
        x=decision_counts.index.tolist(), 
        y=decision_counts.values.tolist(),
        labels={"x":"Decision","y":"Count"}, 
        title="Batch Acceptance vs Rejection"
    )
    bar_json = json.dumps(fig_bar, cls=plotly.utils.PlotlyJSONEncoder)

    # Pie chart: defect proportions
    defect_totals = defects[["critical","major","minor"]].sum()
    # Convert pandas types to Python native types
    fig_pie = px.pie(
        values=defect_totals.values.astype(int).tolist(), 
        names=defect_totals.index.tolist(),
        title="Defect Proportions"
    )
    pie_json = json.dumps(fig_pie, cls=plotly.utils.PlotlyJSONEncoder)

    return render_template("dashboard.html",
                           line_json=line_json,
                           bar_json=bar_json,
                           pie_json=pie_json)

@app.route("/input", methods=["GET", "POST"])
def input_inspection():
    if request.method == "POST":
        try:
            # Get form data
            product_name = request.form.get("product_name")
            batch_size = int(request.form.get("batch_size", 100))
            sample_size = int(request.form.get("sample_size", 10))
            critical_limit = int(request.form.get("critical_limit", 0))
            major_limit = int(request.form.get("major_limit", 2))
            minor_limit = int(request.form.get("minor_limit", 5))

            # Get inspection items
            item_names = request.form.getlist("item_name[]")
            item_expected = request.form.getlist("item_expected[]")
            item_tolerance = request.form.getlist("item_tolerance[]")
            item_measured = request.form.getlist("item_measured[]")
            item_defect = request.form.getlist("item_defect[]")

            # Create inspection object
            inspection = QualityInspection(
                product_name=product_name,
                batch_size=batch_size,
                sample_size=sample_size,
                aql_limits={"critical": critical_limit, "major": major_limit, "minor": minor_limit}
            )

            # Add checks and perform inspections
            for i in range(len(item_names)):
                if item_names[i]:
                    try:
                        expected_val = float(item_expected[i]) if item_expected[i] else item_expected[i]
                    except:
                        expected_val = item_expected[i]
                    
                    tolerance = float(item_tolerance[i]) if item_tolerance[i] else 0
                    inspection.add_check(item_names[i], expected_val, tolerance=tolerance)

            # Perform inspections
            for i in range(len(item_names)):
                if item_names[i] and item_measured[i]:
                    try:
                        measured_val = float(item_measured[i])
                    except:
                        measured_val = item_measured[i]
                    
                    defect_cat = item_defect[i] if item_defect[i] else None
                    inspection.inspect_item(item_names[i], measured_val, defect_category=defect_cat)

            # Save to database
            inspection.save_to_db()
            return redirect("/")
        except Exception as e:
            return f"Error: {str(e)}", 400

    return render_template("input.html")

@app.route("/camera")
def camera():
    """Camera inspection page"""
    return render_template("camera.html")

@app.route("/camera/capture", methods=["POST"])
def capture_image():
    """Capture and analyze image from camera"""
    try:
        data = request.get_json()
        product_name = data.get("product_name", "Camera Inspection")
        camera_data = data.get("image", "")
        
        if not camera_data:
            return jsonify({"error": "No image captured"}), 400
        
        try:
            # Decode base64 image
            image_data = base64.b64decode(camera_data.split(',')[1])
            nparr = np.frombuffer(image_data, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if image is None:
                return jsonify({"error": "Failed to decode image"}), 400
        except Exception as e:
            return jsonify({"error": f"Image decoding error: {str(e)}"}), 400
        
        # Analyze image
        analysis = analyze_image_for_defects(image)
        
        if analysis.get('severity') == 'ERROR':
            return jsonify({"error": f"Image analysis error: {analysis.get('error')}"}), 400
        
        # Save image
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{UPLOAD_FOLDER}/{product_name}_{timestamp}.jpg"
        cv2.imwrite(filename, image)
        
        # Save to database
        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO inspections (product_name, item, measured, expected, tolerance, status, defect_category)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                product_name,
                "Camera Scan",
                f"{analysis.get('defect_percentage', 0)}% defects",
                "0%",
                0,
                analysis.get('severity', 'UNKNOWN'),
                analysis.get('defect_category')
            ))
            
            # Insert defect summary
            cursor.execute("""
                INSERT INTO defect_summary (product_name, critical, major, minor, decision)
                VALUES (?, ?, ?, ?, ?)
            """, (
                product_name,
                1 if analysis.get('defect_category') == 'critical' else 0,
                1 if analysis.get('defect_category') == 'major' else 0,
                1 if analysis.get('defect_category') == 'minor' else 0,
                "REJECT" if analysis.get('defect_category') else "ACCEPT"
            ))
            
            conn.commit()
            conn.close()
        except Exception as e:
            return jsonify({"error": f"Database error: {str(e)}"}), 400
        
        return jsonify({
            "success": True,
            "analysis": analysis,
            "product_name": product_name,
            "filename": filename
        })
    except Exception as e:
        return jsonify({"error": f"Server error: {str(e)}"}), 500

@app.route("/upload-image", methods=["POST"])
def upload_image():
    """Handle image upload"""
    try:
        if 'image' not in request.files:
            return jsonify({"error": "No image file provided"}), 400
        
        file = request.files['image']
        product_name = request.form.get('product_name', 'Unknown')
        
        if file.filename == '':
            return jsonify({"error": "No image selected"}), 400
        
        if not allowed_file(file.filename):
            return jsonify({"error": "File type not allowed. Use: png, jpg, jpeg, gif, bmp"}), 400
        
        # Save file
        filename = secure_filename(f"{product_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file.filename}")
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        file.save(filepath)
        
        # Read and analyze image
        image = cv2.imread(filepath)
        if image is None:
            return jsonify({"error": "Failed to read image file"}), 400
        
        analysis = analyze_image_for_defects(image)
        
        # Save to database
        try:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO inspections (product_name, item, measured, expected, tolerance, status, defect_category)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                product_name,
                "Image Upload",
                f"{analysis.get('defect_percentage', 0)}% defects",
                "0%",
                0,
                analysis.get('severity', 'UNKNOWN'),
                analysis.get('defect_category')
            ))
            
            cursor.execute("""
                INSERT INTO defect_summary (product_name, critical, major, minor, decision)
                VALUES (?, ?, ?, ?, ?)
            """, (
                product_name,
                1 if analysis.get('defect_category') == 'critical' else 0,
                1 if analysis.get('defect_category') == 'major' else 0,
                1 if analysis.get('defect_category') == 'minor' else 0,
                "REJECT" if analysis.get('defect_category') else "ACCEPT"
            ))
            
            conn.commit()
            conn.close()
        except Exception as e:
            return jsonify({"error": f"Database error: {str(e)}"}), 400
        
        return jsonify({
            "success": True,
            "analysis": analysis,
            "product_name": product_name,
            "filename": filename,
            "filepath": filepath
        })
    except Exception as e:
        return jsonify({"error": f"Server error: {str(e)}"}), 500

if __name__ == "__main__":
    app.run(debug=True)
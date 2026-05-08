# Example: How to create and use QualityInspection objects

# Copy the QualityInspection class code here (from tempCodeRunnerFile.python)
import random
import csv
import sqlite3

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
        print(f"Sampled items for inspection: {sampled_items}")
        return sampled_items

    def batch_acceptance(self):
        for category, limit in self.aql_limits.items():
            if self.defects[category] > limit:
                return False
        return True

    def export_csv(self, filename="inspection_report.csv"):
        with open(filename, mode="w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Item", "Measured", "Expected", "Tolerance", "Status", "Defect Category"])
            for item, measured, expected, tol, status, defect in self.results:
                writer.writerow([item, measured, expected, tol, "PASS" if status else "FAIL", defect])
        print(f"Inspection results exported to {filename}")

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
        print("Inspection results saved to database.")

    def report(self):
        print(f"\nInspection Report for {self.product_name}")
        for item, measured, expected, tol, status, defect in self.results:
            print(f"- {item}: measured={measured}, expected={expected}±{tol}, "
                  f"status={'PASS ✅' if status else 'FAIL ❌'} "
                  f"{'(Defect: ' + defect + ')' if defect and not status else ''}")

        print("\nDefect Summary:")
        for category, count in self.defects.items():
            print(f"- {category.capitalize()} defects: {count} (Allowed: {self.aql_limits[category]})")

        overall = self.batch_acceptance()
        print(f"\nBatch Decision: {'ACCEPT ✅' if overall else 'REJECT ❌'}")


# Now create and use QualityInspection objects

# 1. Create a QualityInspection object
inspection = QualityInspection(
    product_name="Widget A",      # Name of your product
    batch_size=100,               # Total items in batch
    sample_size=10,               # How many to inspect
    aql_limits={                  # Acceptable defect limits
        "critical": 0,             # Max critical defects allowed
        "major": 2,                # Max major defects allowed
        "minor": 5                 # Max minor defects allowed
    }
)

# 2. Add inspection checks (define what to measure)
inspection.add_check("length_mm", 50.0, tolerance=0.5)      # Numeric with tolerance
inspection.add_check("width_mm", 30.0, tolerance=0.3)       # Numeric with tolerance
inspection.add_check("weight_g", 100.0, tolerance=5.0)      # Numeric with tolerance
inspection.add_check("color", "Blue")                       # Exact match (string)
inspection.add_check("packaging", "Intact")                 # Exact match (string)

# 3. Perform inspections (measure actual values)
inspection.inspect_item("length_mm", 50.2, defect_category="minor")    # Slightly off - minor defect
inspection.inspect_item("width_mm", 29.8, defect_category=None)        # Within tolerance - PASS
inspection.inspect_item("weight_g", 95.0, defect_category="major")     # Under weight - major defect
inspection.inspect_item("color", "Blue", defect_category=None)         # Exact match - PASS
inspection.inspect_item("packaging", "Damaged", defect_category="critical")  # Wrong - critical defect

# 4. Generate report and save to database
inspection.report()           # Print inspection results
inspection.export_csv()       # Export to CSV file
inspection.save_to_db()       # Save to SQLite database

# The dashboard will automatically show this data!
"""Make a messy 'Downloads' folder full of realistic Indian sample files.

All names, numbers and companies in the documents are made up for testing.
Run directly to create a demo folder:  python tests/samples.py C:\\Users\\me\\Desktop\\demo
"""

import os
import sys
import time
import zipfile

DOCS = {
    "scan0001.pdf": """Airtel
Bharti Airtel Limited
Postpaid Bill
Mobile Number 98XXXXXX21
Bill Date: 14/03/2026
Bill Period: 12 Feb 2026 - 11 Mar 2026
Plan: Airtel Black 599
Data usage 41.2 GB
Monthly rental Rs. 599.00
Taxes Rs. 107.82
Amount Payable Rs. 706.82
Due Date: 01/04/2026""",

    "download (3).pdf": """BSES Rajdhani Power Limited
ELECTRICITY BILL
CA No: 1508XXXX42     Consumer Name: R. Sharma
Bill Date 05-Jan-2026
Billing Period 01 Dec 2025 to 31 Dec 2025
Meter Number 77XX81   Previous Reading 10234   Current Reading 10502
Units Consumed: 268 kWh
Energy Charges 1,742.00
Fixed Charges 250.00
Amount Payable: Rs 2,140.00
Due Date 20-Jan-2026""",

    "Document(7).pdf": """Sharma Electronics Pvt. Ltd.
TAX INVOICE
GSTIN: 07AAKCS1234Q1ZP
Invoice No: SE/25-26/0871          Invoice Date: 22/02/2026
Place of Supply: Delhi (07)
Bill To: Vidhi Kapoor
Description            HSN     Qty   Rate      Taxable Value
Wireless Earbuds       8518    1     2,541.53  2,541.53
CGST @ 9%                                     228.74
SGST @ 9%                                     228.74
Grand Total: Rs. 2,999.00
Amount in words: Rupees Two Thousand Nine Hundred Ninety Nine Only""",

    "e_ticket.pdf": """IRCTC
Electronic Reservation Slip (ERS) - E-Ticket
PNR No: 245XXXX871     Train No./Name: 12004 / LKO SWARN SHTBDI
Quota: GENERAL (GN)
Date of Journey: 18-Apr-2026
Departure* 06:10 18-Apr-2026    Arrival* 12:35 18-Apr-2026
From: NEW DELHI (NDLS)  To: LUCKNOW NR (LKO)
Passenger Details: 1. ANANYA S  21  F  CNF/C3/45
Coach C3   Berth 45
Total Fare: Rs. 1,385.00""",

    "statement.pdf": """HDFC Bank
Statement of Account
Account Number: 501XXXXXXX4412    IFSC: HDFC0001234
Statement Date: 31/01/2026   Period: 01/01/2026 to 31/01/2026
Opening Balance 42,310.55
Date        Narration                       Withdrawal   Deposit    Closing Balance
02/01/26    UPI-SWIGGY-XXXX                 412.00                  41,898.55
05/01/26    NEFT-SALARY ACME LEARNING                    38,000.00  79,898.55
11/01/26    UPI-AIRTEL POSTPAID             706.82                  79,191.73
Closing Balance 79,191.73""",

    "payslip.pdf": """Acme Learning Pvt. Ltd.
Salary Slip for the month of February 2026
Employee Code: AL-0192        Employee Name: Rohan Mehta
Designation: Associate
Earnings                     Deductions
Basic 20,000.00              Provident Fund 2,400.00
HRA 10,000.00                Professional Tax 200.00
Special Allowance 8,000.00
Gross Earnings 38,000.00     Total Deductions 2,600.00
Net Pay: Rs. 35,400.00""",

    "form16.pdf": """FORM NO. 16
[See rule 31(1)(a)]
Certificate under section 203 of the Income-tax Act, 1961 for tax deducted at source on salary
Name and address of the Employer: Acme Learning Pvt. Ltd.
PAN of the Deductor  TAN of the Deductor: DELA12345B
PAN of the Employee: ABCPM1234X
Assessment Year 2026-27
Period with the Employer: 01-Apr-2025 to 31-Mar-2026
Total tax deducted 18,200.00
Date: 15/06/2026""",

    "result.pdf": """UNIVERSITY OF DELHI
Statement of Marks
Name: Priya Verma        Roll No: 25XXX770
Examination: B.Com (Hons) Semester II, May 2026
Subject                         Marks Obtained   Grade
Financial Accounting            78               A
Business Law                    71               B+
SGPA: 8.4         CGPA: 8.2
Result: Pass
Date of Issue: 10/07/2026""",

    "notes.txt": """Principles of Marketing - Unit 3 notes
The marketing mix has four parts: product, price, place and promotion.
A product is anything that can be offered to a market to satisfy a want or need.
Revise the chapter examples before the viva and practise the case study questions.""",
}

ORDER_RECEIPT = """Swiggy
Order Summary
Order ID: 1854XXXX9021
Delivered on 08 Mar 2026
Paneer Butter Masala x1   Rs 289
Garlic Naan x2            Rs 120
Item Total                Rs 409
Delivery fee              Rs 35
Order Total: Rs 444
Paid via UPI
Thank you for your order"""

RESUME_LINES = [
    "Aditi Rao", "aditi.rao@example.com | LinkedIn: linkedin.com/in/aditirao",
    "Education", "B.Com (Hons), Delhi University, 2024-2027",
    "Work Experience", "Product Intern, Example Labs (Jun-Aug 2026)",
    "Projects", "Built a budgeting tracker for students",
    "Skills", "Excel, SQL, financial modelling, public speaking",
]


def _pdf(path, text):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(path, pagesize=A4)
    y = 800
    c.setFont("Helvetica", 10)
    for line in text.splitlines():
        c.drawString(40, y, line)
        y -= 16
    c.save()


def _png_with_text(path, text):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 40 + 44 * len(text.splitlines())), "white")
    d = ImageDraw.Draw(img)
    font = None
    for f in ("arial.ttf", "DejaVuSans.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:\\Windows\\Fonts\\arial.ttf"):
        try:
            font = ImageFont.truetype(f, 30)
            break
        except OSError:
            continue
    font = font or ImageFont.load_default()
    for i, line in enumerate(text.splitlines()):
        d.text((30, 20 + 44 * i), line, fill="black", font=font)
    img.save(path)


def _photo(path):
    from PIL import Image

    img = Image.new("RGB", (640, 480))
    px = img.load()
    for x in range(640):
        for y in range(480):
            px[x, y] = (x % 256, (y * 2) % 256, 150)
    exif = Image.Exif()
    exif[306] = "2026:02:14 18:22:05"
    img.save(path, exif=exif)


def _docx(path, lines):
    body = "".join(f"<w:p><w:r><w:t>{ln}</w:t></w:r></w:p>" for ln in lines)
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("word/document.xml", xml)


def make_samples(folder):
    os.makedirs(folder, exist_ok=True)
    for name, text in DOCS.items():
        p = os.path.join(folder, name)
        if name.endswith(".pdf"):
            _pdf(p, text)
        else:
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
    _png_with_text(os.path.join(folder, "Screenshot 2026-03-08 211412.png"), ORDER_RECEIPT)
    _photo(os.path.join(folder, "IMG_4471.jpg"))
    _docx(os.path.join(folder, "CV final final.docx"), RESUME_LINES)
    with open(os.path.join(folder, "zoom_installer.exe"), "wb") as f:
        f.write(b"MZ" + b"\0" * 1000)
    with open(os.path.join(folder, "movie.mp4.crdownload"), "wb") as f:
        f.write(b"\0" * 100)
    # An exact copy of a bill, as happens when you download twice.
    with open(os.path.join(folder, "scan0001.pdf"), "rb") as a, \
            open(os.path.join(folder, "scan0001 (1).pdf"), "wb") as b:
        b.write(a.read())
    # Make everything look like it finished downloading a while ago.
    old = time.time() - 3600
    for n in os.listdir(folder):
        os.utime(os.path.join(folder, n), (old, old))
    return folder


if __name__ == "__main__":
    print(make_samples(sys.argv[1] if len(sys.argv) > 1 else "daftar-demo"))

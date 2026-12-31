"""Excel export for donation records."""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from receipts import amount_in_words, format_date_display, format_indian_rupees

PRIMARY = "0F5C5A"
ACCENT = "C8963E"
LIGHT = "EAF2F0"
BORDER_COLOR = "BFCBC8"

HEADERS = [
    ("Receipt No.", 18),
    ("Donation Date", 14),
    ("Donor Name", 26),
    ("Donor Address", 42),
    ("PAN", 14),
    ("Mobile", 15),
    ("Email", 30),
    ("Amount (INR)", 16),
    ("Payment Mode", 18),
    ("Donation Category", 20),
    ("Transaction Reference", 24),
    ("Recorded By", 18),
    ("Created At", 20),
]


def build_excel(receipts, filter_summary: str = "") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Receipts"
    ws.sheet_view.showGridLines = False

    thin = Side(style="thin", color=BORDER_COLOR)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    last_col = get_column_letter(len(HEADERS))

    # Title block
    ws.merge_cells(f"A1:{last_col}1")
    ws["A1"] = "Donation Receipts Register"
    ws["A1"].font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor=PRIMARY)
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 30

    ws.merge_cells(f"A2:{last_col}2")
    subtitle = "Exported on " + datetime.now().strftime("%d-%m-%Y %H:%M")
    if filter_summary:
        subtitle += "  |  Filters: " + filter_summary
    ws["A2"] = subtitle
    ws["A2"].font = Font(name="Calibri", size=10, italic=True, color="40514D")
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 20

    header_row = 4
    for col_idx, (label, width) in enumerate(HEADERS, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=label)
        cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=PRIMARY)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.row_dimensions[header_row].height = 28

    receipts = list(receipts)
    first_data_row = header_row + 1
    row_idx = first_data_row
    for receipt in receipts:
        values = [
            receipt["receipt_no"],
            format_date_display(receipt["donation_date"]),
            receipt["donor_name"],
            receipt["donor_address"],
            receipt["pan"],
            receipt["mobile"],
            receipt["email"],
            receipt["amount_paise"] / 100,
            receipt["mode_name"],
            receipt["category_name"],
            receipt["txn_ref"] or "",
            receipt["created_by_name"] or "System",
            receipt["created_at"],
        ]
        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = Font(name="Calibri", size=10, color="1F2A28")
            cell.border = border
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=col_idx in (3, 4, 7, 11),
                horizontal=(
                    "right" if col_idx == 8 else
                    "center" if col_idx in (2,) else "left"
                ),
            )
            if col_idx == 8:
                cell.number_format = '#,##0.00'
        if (row_idx - first_data_row) % 2 == 1:
            for col_idx in range(1, len(HEADERS) + 1):
                ws.cell(row=row_idx, column=col_idx).fill = PatternFill(
                    "solid", fgColor="F5F8F7"
                )
        row_idx += 1

    last_data_row = row_idx - 1
    total_row = row_idx
    for col_idx in range(1, len(HEADERS) + 1):
        cell = ws.cell(row=total_row, column=col_idx)
        cell.border = border
        cell.fill = PatternFill("solid", fgColor=LIGHT)
        cell.font = Font(name="Calibri", size=10, bold=True, color="1F2A28")
    ws.cell(row=total_row, column=1, value="TOTAL")
    ws.cell(row=total_row, column=3,
            value=f"{len(receipts)} receipt(s)")
    total_cell = ws.cell(row=total_row, column=8)
    if receipts:
        total_cell.value = f"=SUM(H{first_data_row}:H{last_data_row})"
    else:
        total_cell.value = 0
    total_cell.number_format = '#,##0.00'
    total_cell.alignment = Alignment(horizontal="right")
    ws.cell(row=total_row, column=4,
            value=("In words: " + amount_in_words(
                sum(r["amount_paise"] for r in receipts)
            )) if receipts else "")

    if receipts:
        ws.auto_filter.ref = f"A{header_row}:{last_col}{last_data_row}"
    ws.freeze_panes = f"A{first_data_row}"

    # Summary sheet
    summary = wb.create_sheet("Summary")
    summary.sheet_view.showGridLines = False
    summary.column_dimensions["A"].width = 30
    summary.column_dimensions["B"].width = 14
    summary.column_dimensions["C"].width = 20
    summary["A1"] = "Summary by Payment Mode and Donation Category"
    summary["A1"].font = Font(name="Calibri", size=14, bold=True, color=PRIMARY)

    mode_totals = defaultdict(lambda: [0, 0])
    category_totals = defaultdict(lambda: [0, 0])
    for receipt in receipts:
        mount = receipt["amount_paise"]
        mode_totals[receipt["mode_name"]][0] += 1
        mode_totals[receipt["mode_name"]][1] += mount
        category_totals[receipt["category_name"]][0] += 1
        category_totals[receipt["category_name"]][1] += mount

    def write_block(start_row: int, title: str, totals) -> int:
        summary.cell(row=start_row, column=1, value=title).font = Font(
            name="Calibri", size=11, bold=True, color="FFFFFF"
        )
        for col in range(1, 4):
            cell = summary.cell(row=start_row, column=col)
            cell.fill = PatternFill("solid", fgColor=PRIMARY)
            cell.border = border
        headers = ["Group", "Receipts", "Total Amount (INR)"]
        for col, text in enumerate(headers, start=1):
            cell = summary.cell(row=start_row, column=col, value=text)
            cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=PRIMARY)
            cell.border = border
        row = start_row + 1
        for name, (count, total) in sorted(totals.items()):
            summary.cell(row=row, column=1, value=name).border = border
            summary.cell(row=row, column=2, value=count).border = border
            amt = summary.cell(row=row, column=3, value=total / 100)
            amt.number_format = '#,##0.00'
            amt.border = border
            row += 1
        return row + 1

    next_row = write_block(3, "By Payment Mode", mode_totals)
    write_block(next_row, "By Donation Category", category_totals)

    # Grand total line on summary
    summary.cell(row=next_row + len(category_totals) + 2, column=1,
                 value="Total Donations").font = Font(bold=True)
    gt = summary.cell(
        row=next_row + len(category_totals) + 2, column=3,
        value=sum(r["amount_paise"] for r in receipts) / 100,
    )
    gt.number_format = '#,##0.00'
    gt.font = Font(bold=True)

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()

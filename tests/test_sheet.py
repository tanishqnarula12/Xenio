"""Sheets of companies (app/mail/sheet.py): Excel and CSV the way people really keep them, and the sample XENIO gives you."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import pytest

from app.foundry.deliverables import make_spreadsheet
from app.mail import sheet
from app.mail.rules import MailError

ROOT = Path(__file__).resolve().parents[1]


def book(tmp_path, *tabs) -> bytes:
    path = tmp_path / "book.xlsx"
    make_spreadsheet(path, [{"name": f"Tab {i}", "rows": rows} for i, rows in enumerate(tabs)])
    return path.read_bytes()


def table(rows) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue().encode()


def who(got) -> list[dict]:
    return sheet.people([c["kind"] for c in got["columns"]], got["rows"])


def kinds(rows, **_) -> dict:
    got = sheet.understand([list(map(str, r)) for r in rows])
    return {c["title"]: c["kind"] for c in got["columns"]}


def test_a_sheet_from_a_placement_cell(tmp_path):
    """A title above it, serial numbers, headings in their own words, two addresses in one cell, a phone number that is not used."""
    data = book(tmp_path, [["Placement contacts 2026"], ["S.No", "Name of Company", "HR Names", "Designation", "Mail ID", "Phone", "Job Role"],
                           ["1", "Acme Software Pvt Ltd", "Ms. PRIYA SHARMA", "HR Manager", "Priya@Acme.co", "9876543210", "SDE Intern"],
                           ["2", "Bolt", "HR Team", "", "jobs@bolt.io; rahul@bolt.io", "", "Backend Developer"], ["3", "Cedar", "N/A", "-", "not found", "", ""]])
    got = sheet.read("contacts.xlsx", data)
    assert {c["title"]: c["kind"] for c in got["columns"]} == {"S.No": "", "Name of Company": "company", "HR Names": "person", "Designation": "title", "Mail ID": "address", "Phone": "", "Job Role": "role"}
    assert [(p["company"], p["person"], p["title"], p["address"], p["role"]) for p in who(got)] == [
        ("Acme Software Pvt Ltd", "Priya Sharma", "HR Manager", "priya@acme.co", "SDE Intern"), ("Bolt", "", "", "jobs@bolt.io", "Backend Developer"),
        ("Bolt", "", "", "rahul@bolt.io", "Backend Developer"), ("Cedar", "", "", "", "")]


@pytest.mark.parametrize("headings, row, expected", [
    (["Company", "Email", "Role"], ["Acme", "p@acme.co", "Backend intern"], {"Company": "company", "Email": "address", "Role": "role"}),
    (["Company", "Email", "Role"], ["Acme", "p@acme.co", "HR Manager"], {"Company": "company", "Email": "address", "Role": "title"}),  # what they are there, not what you want
    (["Name", "Email"], ["Priya Sharma", "priya@acme.co"], {"Name": "person", "Email": "address"}),
    (["Name", "Email"], ["Acme", "careers@acme.co"], {"Name": "company", "Email": "address"}),
    (["Email", "Email Sent?", "Company"], ["p@acme.co", "yes", "Acme"], {"Email": "address", "Email Sent?": "", "Company": "company"}),
    (["First Name", "Last Name", "Organisation", "E-mail"], ["Priya", "Sharma", "Acme", "p@acme.co"], {"First Name": "person", "Last Name": "", "Organisation": "company", "E-mail": "address"}),
    (["Company Name", "Career page", "Status"], ["Acme", "https://acme.co/careers", "applied"], {"Company Name": "company", "Career page": "note", "Status": ""}),
])
def test_headings_are_read_as_people_write_them(headings, row, expected):
    assert kinds([headings, row]) == expected


def test_a_first_and_a_last_name_become_one():
    got = sheet.understand([["First Name", "Last Name", "Company", "Email"], ["Priya", "Sharma", "Acme", "p@acme.co"]])
    assert who(got)[0]["person"] == "Priya Sharma"


def test_a_sheet_without_headings_and_a_company_written_once_for_several_people():
    got = sheet.read("x.csv", table([["Acme Labs", "Priya", "priya@acmelabs.co"], ["", "Rahul", "rahul@acmelabs.co"], ["Bolt", "Mia", "mia@bolt.io"]]))
    assert [c["kind"] for c in got["columns"]] == ["company", "person", "address"]
    assert [(p["company"], p["person"]) for p in who(got)] == [("Acme Labs", "Priya"), ("Acme Labs", "Rahul"), ("Bolt", "Mia")]


def test_merged_cells_and_an_address_behind_a_name(tmp_path):
    data = book(tmp_path, [["Company", "HR", "Email"], ["Acme", "Priya", "Write to her"], ["", "Rahul", "rahul@acme.co"]])
    old = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            part = old.read(name)
            if name == "xl/worksheets/sheet1.xml":
                link = b'<mergeCells count="1"><mergeCell ref="A2:A3"/></mergeCells><hyperlinks><hyperlink ref="C2" r:id="rId9" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></hyperlinks></worksheet>'
                part = part.replace(b"</worksheet>", link)
            new.writestr(name, part)
        new.writestr("xl/worksheets/_rels/sheet1.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId9" Target="mailto:priya@acme.co?subject=Hi" Type="x"/></Relationships>')
    assert [(p["company"], p["person"], p["address"]) for p in who(sheet.read("a.xlsx", out.getvalue()))] == [("Acme", "Priya", "priya@acme.co"), ("Acme", "Rahul", "rahul@acme.co")]


def test_the_tab_with_the_companies_is_taken(tmp_path):
    got = sheet.read("a.xlsx", book(tmp_path, [["Read me first"], ["Some words"]], [["Company", "Email"], ["Acme", "p@acme.co"]]))
    assert got["tab"] == "Tab 1" and who(got)[0]["company"] == "Acme"


@pytest.mark.parametrize("name, data, why", [
    ("a.numbers", b"PK..", "Export To, Excel"), ("a.xls", b"\xd0\xcf\x11\xe0rest", "save it as .xlsx"), ("a.xlsx", b"PK\x03\x04broken", "could not be read"), ("a.csv", b"", "empty"),
    ("a.csv", b"Company,Email\n", "no companies under them"), ("a.csv", b"x" * (sheet.MAX_BYTES + 1), "too large"), ("a.pdf", b"%PDF\x00\x01\x00", "not a sheet"),
], ids=["numbers", "xls", "broken", "empty", "headings", "too-large", "pdf"])
def test_what_cannot_be_read_says_what_to_do(name, data, why):
    with pytest.raises(MailError, match=why):
        sheet.read(name, data)


def test_a_sheet_with_a_huge_inside_is_not_opened():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"0" * (sheet.MAX_OPEN + 1))
    with pytest.raises(MailError, match="too large"):
        sheet.read("bomb.xlsx", out.getvalue())


def test_only_five_hundred_at_a_time_and_the_rest_is_said():
    got = sheet.read("a.csv", table([["Company", "Email"], *([f"Firm {i}", f"hr@firm{i}.co"] for i in range(620))]))
    assert len(got["rows"]) == 500 and got["left_out"] == 120


@pytest.mark.parametrize("cell, name", [("Ms. Priya Sharma (HR)", "Priya Sharma"), ("priya", "Priya"), ("HR Team", ""), ("Hiring Manager", ""), ("N/A", ""), ("Dr McKay", "McKay"), ("priya@acme.co", ""), ("आशा वर्मा", "आशा वर्मा")])
def test_a_name_is_fit_for_a_greeting_or_left_out(cell, name):
    assert sheet._person(cell) == name


def test_the_jobs_own_page_is_kept_and_a_job_board_is_not():
    row = sheet.people(["company", "site", "note"], [["Acme", "https://acme.co/careers/backend-intern", ""], ["Bolt", "https://www.linkedin.com/company/bolt", "https://www.linkedin.com/jobs/view/1"]])
    assert row[0]["site"] == "acme.co" and sheet.posting(row[0]["note"]) == "https://acme.co/careers/backend-intern"
    assert row[1]["site"] == "" and sheet.posting(row[1]["note"]) == ""


def test_the_sample_is_the_one_in_the_app_and_works_once_it_is_filled_in(tmp_path):
    kept = (ROOT / "ui/public/xenio-companies.xlsx").read_bytes()
    tabs = dict(sheet.tabs(kept))
    assert tabs == {"Companies": sheet.SAMPLE, "How to fill it in": sheet.HOW}, "run: python -m app.mail.sheet ui/public/xenio-companies.xlsx"
    with pytest.raises(MailError, match="only the example rows"):
        sheet.read("xenio-companies.xlsx", kept)
    got = sheet.read("mine.xlsx", book(tmp_path, [*sheet.SAMPLE, ["Acme", "Priya", "priya@acme.co", "Backend intern", "acme.co", "Seen at the fest"]]))
    assert got["examples"] == 3 and [c["kind"] for c in got["columns"]] == ["company", "person", "address", "role", "site", "note"]
    assert who(got) == [{"company": "Acme", "person": "Priya", "title": "", "address": "priya@acme.co", "role": "Backend intern", "site": "acme.co", "note": "Seen at the fest"}]

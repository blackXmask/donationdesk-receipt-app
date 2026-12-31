# Freelancer Proposal — Automated Donation Receipt Generation Software

> **Draft — review before sending.** Replace every `[bracketed placeholder]` with
> your own verified details (portfolio links, years of experience, timezone,
> etc.). Do not invent past clients, metrics or project names. Pricing and
> timeline below are suggested drafts; adjust them to your rate and the client's
> budget. The five numbered answers map to the five questions in the job brief.

---

## Short cover note

Hi,

I have built a working version of the software you described: a secure web app
that issues 80G donation receipts with unique numbers like `AB-DN-0001`, produces
print-ready A4 PDFs, keeps a searchable register, exports filtered data to Excel
and includes one-click backup/restore. It already supports Axis Bank, IDFC Bank
and Cash, plus General and Corpus donations, and new banks, modes or categories
can be added from the admin panel without code changes.

I can demonstrate the running app and sample PDFs over chat, then tailor
branding, test it with your staff and deploy it to your server or help you host
it. I have not seen the reference receipt image in the job attachment section —
if you share it, I will match the layout.

I am available to start immediately and can deliver in **7 working days**.
Please see my answers below.

Regards,
[Your name]
[Phone / Email / Freelancer profile]

---

## 1. What technology stack will you use?

**Stack:** Python 3, Flask, SQLite, server-rendered Jinja2/HTML/CSS and
WeasyPrint for PDFs, with openpyxl for Excel and Pillow for logo processing.
In production it runs on Gunicorn behind Nginx on a Linux VPS.

**Why this stack fits this project:**

* **Receipt PDFs:** each receipt is designed as an HTML/CSS A4 page and
  converted to PDF by WeasyPrint. This keeps the layout pixel-precise,
  supports the ₹ symbol and Indian number formatting, embeds the uploaded logo,
  and makes future design changes a template edit. PDFs are stored per receipt
  and re-downloadable or reprintable at any time.
* **Numbering and concurrency:** the receipt number is
  `mode-code + category-code + global serial` with a zero-padded serial
  (`AB-DN-0001`, `IB-DN-0002`, `CH-CP-0003`). The counter is read and updated
  inside a SQLite `BEGIN IMMEDIATE` transaction with unique constraints on both
  the number and serial, so simultaneous users cannot receive the same number
  and failed submissions do not consume a serial. This is covered by automated
  concurrency tests.
* **Database:** SQLite (WAL mode, foreign keys on) needs no separate database
  server, is easy to back up as a single consistent snapshot, and handles a
  trust's receipt volume comfortably. I use safe parameterised SQL throughout.
* **Security:** passwords are hashed, login is throttled, CSRF tokens protect
  every form, and security headers (CSP, frame options, etc.) are sent on every
  response. Admin and staff roles separate management from daily receipt entry.
* **Excel export:** openpyxl generates a formatted register plus a summary sheet
  by payment mode and donation category.
* **Scalability:** payment modes and donation categories are database-driven; an
  admin can add a new bank/category with its code from the UI, and the global
  serial continues unaffected. Existing receipts keep the names and codes that
  applied when they were issued.
* **Deployment:** Gunicorn + Nginx + systemd on any Ubuntu/Debian VPS, with
  free HTTPS via Let's Encrypt. No paid runtime licences.

---

## 2. What is your estimated timeline?

**7 working days** from kick-off to handover (I can start immediately).

| Day | Milestone |
|---|---|
| Day 1 | Kick-off call, confirm org details, 80G wording, receipt layout/sample, bank and category list, hosting choice |
| Day 2–3 | Apply branding and any layout changes to the receipt; configure modes, categories and users; confirm all fields and validations |
| Day 4 | Deploy to staging server (or share a temporary demo URL), load sample data, test PDFs, Excel export and search |
| Day 5 | Your UAT — you try real scenarios and send feedback |
| Day 6 | Fixes from UAT, final deployment on your server/domain, HTTPS, scheduled backups |
| Day 7 | Handover: admin walkthrough, user guide, deployment notes, backup/restore drill, source code handover |

A working demo of the core application already exists, which reduces
development time and lets you validate the approach from day one. If you
supply the reference receipt design on Day 1, layout alignment happens inside
this timeline.

---

## 3. What will it cost?

**Fixed price: ₹28,000** (or equivalent in your currency) for the full scope in
the brief:

* Web application with secure login, admin and staff roles
* Receipt form with all requested donor and donation fields
* Automatic unique receipt numbering (`AB-DN-0001` format) with concurrency safety
* Automatic A4 PDF generation with logo/name/address, donor details, amount in
  figures and words, 80G declaration, signatory and footer
* Dashboard totals and recent activity
* Receipt register with search (receipt no., donor name, PAN, date), filters by
  bank/category/date, view, download, print/reprint
* Excel export of filtered receipts with summary sheet
* Admin panel for organisation details, logo, receipt design, signatory,
  80G declaration, payment modes and donation categories
* Backup and restore (database + PDFs + logos) with automatic safety backup
* Deployment on one server you provide (or my staging server for UAT), HTTPS
  setup guidance, and scheduled backup setup
* Written user guide, deployment guide, full source code and ownership handover
* 30 days of free bug-fix support after handover

**Payment schedule (suggested):** 30% to start, 40% after UAT approval, 30% on
handover. Payments through Freelancer milestones are welcome.

**Not included (available as optional add-ons, quoted separately):**

* Automated email/WhatsApp delivery of PDF receipts — approx. ₹6,000
* Data migration from your existing Excel/software — approx. ₹3,000–₹6,000
  depending on data quality
* Custom statutory reports (for example Form 10BD-style exports) — scoped on request
* Server/VPS fee and domain name (paid directly by you to the provider;
  typically ₹400–₹800 per month for a small VPS)

No paid plugins or licences are required.

---

## 4. Have you built similar projects before?

I have built **this working donation receipt application** specifically for this
requirement — donor records, 80G receipt PDFs, unique numbering under concurrent
use, dashboard, Excel export, admin configuration and backup/restore. I can
walk you through the code and share sample PDFs and the Excel export in chat
before you hire.

Other relevant projects I can share:

* **[Project name]** — [one line on what it did, e.g. "billing/invoice PDF
  generation for a small business"], [tech stack], [link or reference available
  on request].
* **[Project name]** — [one line, e.g. "role-based admin panel and reporting for
  a nonprofit/school"], [tech stack], [link or reference available on request].
* **[Project name]** — [one line on a related automation, PDF or data-export
  project], [tech stack], [link or reference available on request].

> *Note to self: remove any bullet you cannot back up, and link only to work
> you actually delivered. If you have no other public portfolio pieces, keep the
> first paragraph and offer a live demo/code walkthrough instead.*

---

## 5. What support and maintenance do you provide after delivery?

* **30 days of free bug-fix support** from handover: any defect in the delivered
  features (PDF generation, numbering, reports, backup/restore, login) is fixed
  at no charge, with remote support during [your working hours/timezone].
* **Handover training:** a guided walkthrough for your admin and staff (screen
  share, recorded if you wish), plus the written user guide and deployment guide.
* **Documentation:** step-by-step instructions for creating receipts, adding
  banks/categories, managing users, scheduled backups and restoring on a new
  server.
* **Paid maintenance (optional, after the free period):**
  * **Annual maintenance — ₹15,000/year:** security and dependency updates,
    database/backup health check, small text/config tweaks, priority email
    support (next business day).
  * **Monthly maintenance — ₹1,500/month:** same as above on a monthly rolling
    basis.
  * **New feature development:** quoted per request before starting.
* **Ownership:** you receive the complete source code and documentation. You
  are free to run, modify and maintain it yourself or with another developer;
  there is no lock-in. Third-party components are open-source (BSD/MIT-type
  licences) and free to use.
* **Response time:** I aim to acknowledge support requests within [e.g. one
  business day] and fix critical issues (cannot issue receipts or log in)
  within [e.g. 24–48 hours].

---

## Questions I would ask before starting

1. What exact organisation name, address, PAN, 80G approval number and
   authorised signatory should appear on the receipt?
2. Can you share the reference receipt image/layout you want matched?
3. Do you want any banks, payment modes or donation categories beyond Axis
   Bank, IDFC Bank, Cash and General/Corpus Donation?
4. How many users need access, and do you need admin + staff roles only?
5. Where will it be hosted — your existing server/domain, or should I help
   arrange a small VPS? (Server cost is paid directly to the provider.)
6. Should the receipt date on the PDF be the donation date, the issue date, or
   both? (The demo prints the donation date and records creation time separately.)

---

## One-line summary for the Freelancer cover letter

> I have already built a working Flask + SQLite + WeasyPrint app for this brief:
> unique concurrency-safe `AB-DN-0001` numbering, 80G PDF receipts, dashboard,
> search/filter, Excel export, admin-configurable banks/categories, roles and
> backup/restore. Fixed price ₹28,000, delivery in 7 working days, 30 days free
> support, full source code and ownership handover. I can demo it now and align
> the receipt design to your sample.

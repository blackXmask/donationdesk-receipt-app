# User Guide — DonationDesk

This guide is for staff who issue receipts and administrators who manage
organisation details, users and backups.

---

## 1. Signing in

1. Open the application URL in a browser.
2. Enter your username and password and click **Sign in**.
3. After five failed attempts, sign-in for that username and IP address is
   paused for 5 minutes for security.

To sign out, click **Sign out** at the bottom of the sidebar, or click your
**account chip** (your name and photo at the bottom of the sidebar) or your
profile in the top bar to open the account panel, then choose **Sign out**.
Sessions expire after 8 hours of use.

**First-time administrator:** sign in with `admin` / `Admin@12345`, then open
the account panel → **Change password** and set your own password (minimum 8
characters). Do not keep the default password on a live system.

---

## 1a. Your profile and account menu

Click your **name/avatar chip** at the bottom of the sidebar or your avatar in
the top bar to open the account drawer. From there you can reach:

* **My profile & photo** — change your display name and upload a profile
  picture (DP). PNG, JPG or WebP up to 2 MB; the image is cropped-scaled to a
  512 px square and optimised automatically. Tick *Remove my current photo* to
  go back to your initials. Your photo appears in the sidebar, top bar, account
  drawer and Users list.
* **Change password** — update your sign-in password.
* **Administration shortcuts** (administrators only) — organisation settings,
  modes & categories, users, and backup & restore.

The **Workspace** and **Administration** headings in the sidebar are clickable
toggles. Collapse a section to keep the menu short; the open/closed choice is
remembered in your browser.

On phones and tablets, tap the ☰ button in the top bar to slide the sidebar in,
and tap the dark area to close it.

---

## 2. Dashboard

The dashboard is the home page after sign-in. It shows:

* **Total received** — count and amount for all receipts.
* **This month** — count and amount for receipts dated in the current month.
* **Today** — count and amount for receipts dated today.
* **By payment mode** and **by donation category** — totals split for each.
* **Last 6 months** — a simple bar chart of donation amounts by month.
* **Recent receipts** — the 8 most recently issued receipts, each linking to
  its details.
* **Recent activity** — an audit trail of logins, receipt creation, exports,
  settings changes, PDF regeneration and restores.

---

## 3. Issuing a new receipt

Click **New Receipt** in the sidebar and fill the form:

| Field | Rules |
|---|---|
| Donor Name | Required, 2–120 characters |
| Donation Amount (INR) | Required, greater than zero, up to 2 decimal places, maximum ₹100 crore. Commas, `₹`, `Rs.` and `INR` are accepted |
| Donation Date | Required, on or after 01-01-2000 and not in the future. Defaults to today |
| Donor Address | Required, 5–500 characters |
| PAN | Required, 10 characters in the format `ABCDE1234F` (uppercase; spaces removed automatically) |
| Mobile | Required, 10-digit Indian mobile number starting with 6–9. `+91` and leading `0` are stripped automatically |
| Email | Required, valid email address |
| Received In | Required, one of the active payment modes (default: Axis Bank, IDFC Bank, Cash) |
| Nature of Donation | Required, one of the active categories (default: General Donation, Corpus Donation) |
| Transaction Reference | Optional, up to 60 characters (for example UTR, cheque number or UPI reference) |

Click **Generate Receipt**. The app:

1. Validates every field. If something is wrong, the form is shown again with
   messages and nothing is saved. Invalid attempts never use up a receipt
   number.
2. Assigns the next global serial and creates the receipt number, for example
   **`AB-DN-0007`**.
3. Saves the receipt and creates a one-page A4 PDF in the background.
4. Opens the receipt detail page with a success message.

If the PDF cannot be created (for example, a temporary server problem), the
receipt is still saved with its number. Open the receipt and click
**Regenerate PDF** to try again.

### How receipt numbers work

`MODE-CATEGORY-SERIAL`, for example:

* `AB-DN-0001` — first receipt, Axis Bank, General Donation
* `IB-DN-0002` — second receipt, IDFC Bank, General Donation (serial is shared by all modes)
* `CH-CP-0003` — third receipt, Cash, Corpus Donation

The serial never restarts, is never reused and is safe when several staff
submit receipts at the same moment. After `9999` it continues as `10000`,
`10001`, and so on.

---

## 4. Receipt detail, download, print and reprint

From the receipt list or dashboard, click a receipt number to open its detail
page. You can:

* **Download PDF** — saves `<receipt-no>.pdf` (A4, one page).
* **Open PDF** — opens the stored PDF in the browser.
* **Print / Reprint** — opens a print-ready page with a toolbar. Click
  **Print / Save as PDF** in the toolbar (or press `Ctrl+P` / `Cmd+P`). The
  toolbar and buttons are not printed. Add `?auto=1` to the print URL to open
  the browser print dialog automatically.
* **Regenerate PDF** — rebuilds the stored PDF using the current organisation
  details, logo, colours and template. Use this after changing branding if an
  older receipt should reflect the new design.
* **Back to receipts** — returns to the list.

The receipt PDF includes the organisation logo, name and address; receipt
number, receipt date and donation date; donor details (name, address, PAN,
mobile, email, transaction reference); amount in figures and words; payment
mode and donation category; 80G declaration, approval number and validity;
authorised signatory name and designation; and the footer note. The footer
states that it is a computer-generated receipt.

---

## 5. Finding receipts and exporting to Excel

Open **All Receipts**. Use the filter bar:

* **Search** — matches receipt number (for example `AB-DN-0002`), donor name,
  PAN, mobile, email or transaction reference.
* **Received In** — filter by payment mode.
* **Nature** — filter by donation category.
* **From / To** — donation date range.
* **Sort** — newest first, oldest first, amount high to low, or amount low to
  high.

The header shows how many receipts match and the total amount. The list shows
20 receipts per page with pagination. Filters remain active while paging.

Click **Export Excel** to download an `.xlsx` workbook containing **only the
currently filtered results**, in the selected sort order. The workbook has:

* **Receipts** sheet — title, export time and active filters, columns for
  receipt number, donation date, donor name, address, PAN, mobile, email,
  amount, payment mode, category, transaction reference, recorded-by user and
  creation timestamp, plus a TOTAL row with amount in words and Excel filters
  and frozen headers.
* **Summary** sheet — totals grouped by payment mode and by donation category,
  with an overall total.

On a clean list (no filters) this exports the complete register.

---

## 6. Administrator: organisation and receipt template

Administrators see the **Administration** section in the sidebar (click the
heading to expand or collapse it). Open **Organisation & Template** to edit:

* **Organisation Name** and **Address** (printed in the receipt header and used
  in the declaration placeholder `{org_name}` and `{org_address}`).
* **Organisation PAN**, **Phone**, **Email**.
* **80G Approval Number** and **80G Valid Until** (placeholders
  `{org_80g_number}`, `{org_80g_valid_until}`).
* **Receipt Title** (for example "Donation Receipt" or "Contribution Receipt").
* **Template Style** — `Classic` (framed, traditional) or `Modern` (clean
  top-band layout).
* **Primary Colour** and **Accent Colour** — 6-digit hex codes such as
  `#0f5c5a`; use the colour picker or type a code.
* **Logo** — upload PNG, JPG or WebP up to 2 MB. The image is resized and
  converted to a transparent/optimised PNG automatically. Tick *Remove custom
  logo* to return to the built-in emblem.
* **Signatory Name** and **Designation**.
* **Declaration** — shown in the 80G box. Placeholders you can use:
  `{org_name}`, `{org_pan}`, `{org_80g_number}`, `{org_80g_valid_until}`,
  `{org_email}`, `{org_phone}`, `{org_address}`.
* **Footer Note** — printed at the bottom of the receipt.

Click **Save settings**. Changes apply immediately to the browser print view
and to all newly created receipts. Existing stored PDFs keep their old design
until you click **Regenerate PDF** on that receipt.

Keep the declaration and footer reasonably concise so the receipt stays on one
A4 page.

---

## 7. Administrator: modes and categories

Open **Modes & Categories** to manage the two drop-down lists used on receipts.

Each payment mode (for example Axis Bank, IDFC Bank, Cash) and each donation
category (for example General Donation, Corpus Donation) has:

* **Code** — 1–6 uppercase letters/digits (for example `AB`, `IB`, `CH`, `DN`,
  `CP`). Printed in the receipt number. Existing codes can be changed, but
  changing a code affects only future receipts.
* **Name** — label shown in forms, lists and receipts.
* **Sort order** — lower numbers appear first.
* **Active** — only active items appear on the *New Receipt* form. Inactive
  items remain in list filters and on existing receipts.

To add an item, fill the row at the top of the card and click **Add**. To edit,
change the fields in an existing row and click **Save**.

**Adding a new bank or category is purely configuration** — for example, add
mode code `HD` / name `HDFC Bank`, then issue a receipt; it becomes
`HD-DN-0012` with the next global serial. Removing or deactivating a code does
not renumber anything.

At least one active mode and one active category are required to create
receipts.

---

## 8. Administrator: users

Open **Users** to:

* **Create a user** — choose a username (3–32 letters, digits, dots, dashes or
  underscores), display name, role and a password of at least 8 characters.
  * **Admin** — can do everything, including settings, codes, users and backup.
  * **Staff** — can sign in, view the dashboard, create receipts, search/export,
    download/print/regenerate PDFs and change their own password. Staff cannot
    open administration pages.
* **Deactivate / reactivate** a user. Deactivated users cannot sign in. You
  cannot deactivate your own account or the last active administrator.
* **Reset password** for another user.

Give each staff member their own login so the audit trail records who issued
each receipt.

---

## 9. Administrator: backup and restore

Open **Backup & Restore**.

### Create and download a backup

Click **Create backup now**. The app creates a ZIP containing a consistent
snapshot of the database, all stored receipt PDFs, uploaded logos and a
manifest. It appears under **Available backups** with its date and size; click
**Download ZIP** and keep it somewhere safe (another drive or cloud storage).

The page also displays the current database size and number of stored PDFs.

### Restore from a backup

1. Click **Choose file** and select a backup ZIP created by this app.
2. Click **Restore backup** and confirm.
3. If the file is valid, the app first saves a safety backup of the current
   data, then replaces the database, receipt PDFs and logos from the ZIP. All
   users are signed out and must sign in again.
4. If validation fails, nothing is replaced and an error is shown.

> **Warning:** Restoring replaces all current data with the data in the backup.
> Receipts created after that backup are removed. Always download a copy of
> your latest backup before a major change.

Restore is an administrator-only action; do it during a quiet period.

---

## 10. Frequently asked questions

**Can a receipt number be reused if I make a mistake?**
No. Receipts cannot be deleted or renumbered from the app, which keeps the
register continuous for audit. If a receipt was issued with wrong donor
details, contact the administrator; the original record stays in the register.

**A receipt shows old branding after I changed the logo or colours.**
Click **Regenerate PDF** on the receipt detail page. New receipts use the new
settings automatically.

**Why does the PDF say "computer-generated receipt"?**
The footer note is editable in *Organisation & Template*. The default wording
reflects that the receipt is system generated and carries an authorised
signatory block rather than a handwritten signature.

**The amount in words looks different from my earlier software.**
Amounts use the Indian numbering system: Thousand, Lakh and Crore (for example
"Rupees One Lakh Twenty-Five Thousand and Fifty Paise Only").

**Can I filter by bank and export only those receipts?**
Yes. Choose the mode in *All Receipts*, optionally set a date range, then click
**Export Excel**. The workbook contains exactly the filtered rows.

**A staff member forgot their password.**
An administrator can reset it from **Users**. If the only administrator forgets
the password, someone with server access can create a new admin from the
command line: `flask --app app create-user`.

**Where is the data stored?**
In the `instance/` folder next to `app.py`: `receipts.db` (database),
`receipts/` (PDFs), `logos/` (uploaded logos), `backups/` (backup ZIPs) and
`secret.key`. Back up using the app's backup feature; do not copy only the
database file while the app is running.

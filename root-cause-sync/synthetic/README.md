# Online synthetic Workbench

The public fixture runs from a fresh repository checkout. It uses the existing
case-feed planner and an authenticated loopback HTTP service. Both target rows
are in-memory synthetic records; operation plans are single use.

1. Install Python 3.12 or later and run `python -m pip install -r root-cause-sync/synthetic/requirements.txt`.
2. Run `python root-cause-sync/synthetic/run.py` and open the printed URL. On
   Windows, double-click `root-cause-sync/synthetic/Open-ONES-Synthetic.cmd`.
   Use the generated fixture-only login printed in the launcher. The browser
   handles HTTP authentication without exposing the credential to JavaScript.
3. Select a synthetic Excel or JSON file. For Excel, the first row must contain
   `localCaseId`, `sourceTicketKey`, and `remarks`, in that order. Use
   `SAMPLE-101` and `SAMPLE-102` and two source lines per row, labelled
   根因 and 解决办法. JSON uses the usual complete CASE_FEED schema.
   Preview, explicitly save the fixture batch, then refresh readback.
4. Run `python -B root-cause-sync/synthetic/check.py` for the normal-launcher
   HTTP acceptance using generated Excel and JSON fixtures.

The existing public History Workbench builder and production read-side Bridge
remain at the entry points listed in SOURCE_CHECKPOINT.md. The synthetic
browser adapter uses same-origin HTTP Basic authentication on loopback. A real
ONES integration still needs the site's supported signed-in session binding,
trusted extension registration and document/revocation evidence listed there.
Synthetic fixture saves provide no production-write acceptance.

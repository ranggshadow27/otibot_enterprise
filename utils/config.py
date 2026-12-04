# utils/config.py

URL_OPEN_TICKET = "https://cboss.mahaga-pratama.co.id/BB_TICKETING/ticket/index"
URL_TICKET_LIST = "https://cboss.mahaga-pratama.co.id/BB_TICKETING/ticket_list_snt/index"

BROWSER_WINDOW_KEYWORD = "Enterprise Browser"

TITLE_OPEN_TICKET = "Open Ticket - CBOSS MAHAGA"
TITLE_LOGIN = "BSS - CBOSS MAHAGA"
TITLE_DASHBOARD = "Dashboard - CBOSS MAHAGA"


# Timeouts & Delays
PAGE_LOAD_TIMEOUT = 15.0
LOGIN_WAIT_SECONDS = 10.0
POLL_INTERVAL = 0.25
MODAL_SEARCH_TIMEOUT = 15.0

# Kolom wajib Excel
REQUIRED_EXCEL_COLS = [
    "site_id",
    "indication",
    "trouble",
    "remark",
    "action",
    "problem_map",
    "trouble_category",
]
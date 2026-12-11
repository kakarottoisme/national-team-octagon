"""Read the market-wide maintenance ratio from public CSData daily reports."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html.parser import HTMLParser
from io import BytesIO
import json
import math
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
import warnings

from backend_io import write_json_atomic

BASE = 'https://www.csdata.cn/cmsmc/cgfb/rzrqsj/rzrqscmrsjtj/index.html'
PATH = 'data/margin_collateral.json'
SCHEMA = 'csdata-margin-collateral-1'
TITLE = re.compile(r'融资融券市场每日数据统计\s*(\d{8})')


def official(url, extension):
    parts = urlsplit(url)
    return (parts.scheme == 'https' and parts.netloc == 'www.csdata.cn'
            and parts.path.startswith('/cmsmc/') and parts.path.lower().endswith(extension))


def fetch(url):
    with urlopen(Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=12) as response:
        if not official(response.geturl(), '.xlsx' if url.lower().endswith('.xlsx') else '.html'):
            raise ValueError('unexpected CSData redirect')
        return response.read(1_000_001)


class Listing(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.page, self.anchor, self.text, self.reports, self.next = page, None, [], {}, None

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.anchor, self.text = dict(attrs), []

    def handle_data(self, text):
        if self.anchor is not None:
            self.text.append(text)

    def handle_endtag(self, tag):
        if tag != 'a' or self.anchor is None:
            return
        label = ''.join(self.text).strip()
        match = TITLE.fullmatch(label)
        if match and self.anchor.get('href'):
            link = urljoin(self.page, self.anchor['href'])
            if official(link, '.xlsx'):
                day = datetime.strptime(match[1], '%Y%m%d').date().isoformat()
                if day in self.reports and self.reports[day] != link:
                    raise ValueError('conflicting CSData dates')
                self.reports[day] = link
        if label == '下页' and self.anchor.get('tagname'):
            link = urljoin(self.page, self.anchor['tagname'])
            if official(link, '.html') and urlsplit(link).path.rsplit('/', 1)[0] == urlsplit(BASE).path.rsplit('/', 1)[0]:
                self.next = link
        self.anchor = None


def parse_report(raw, day):
    from openpyxl import load_workbook
    from openpyxl.utils.datetime import from_excel
    if len(raw) > 1_000_000:
        raise ValueError('oversize CSData workbook')
    # CSData's files omit the default style; the actual cell format is explicit.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message="Workbook contains no default style.*", category=UserWarning)
        workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        if len(workbook.worksheets) != 1:
            raise ValueError('unexpected CSData workbook structure')
        dates, ratios = [], []
        for row in workbook.active.iter_rows():
            for i, cell in enumerate(row):
                text = str(cell.value or '').strip()
                if text == '统计指标':
                    for v in row[i+1:]:
                        raw_date = v.value
                        if type(raw_date) in (int, float) and 30_000 <= raw_date <= 70_000 and raw_date == int(raw_date):
                            raw_date = from_excel(raw_date, workbook.epoch)
                        if isinstance(raw_date, date):
                            dates.append(raw_date.date().isoformat() if isinstance(raw_date, datetime) else raw_date.isoformat())
                if text == '平均维持担保比例':
                    ratios.extend((v.value, v.number_format) for v in row[i+1:] if v.value is not None)
        if dates != [day] or len(ratios) != 1:
            raise ValueError('CSData workbook date or target field does not match')
        value, fmt = ratios[0]
        if type(value) not in (float, int) or '%' not in fmt or not math.isfinite(value) or not 0 < value < 10:
            raise ValueError('invalid CSData ratio unit or value')
        return round(value * 100, 6)
    finally:
        workbook.close()


def update(root, through, pages=1, read=fetch):
    path = Path(root)/PATH
    old = json.loads(path.read_bytes()) if path.exists() else {'schema': SCHEMA, 'days': {}}
    if old.get('schema') != SCHEMA or not isinstance(old.get('days'), dict):
        raise ValueError('invalid saved maintenance ratios')
    records = dict(old['days'])
    if pages == 1 and through in records:
        return False, True, []
    links, url, seen = {}, BASE, set()
    for _ in range(pages):
        if not url or url in seen:
            break
        seen.add(url)
        listing = Listing(url)
        listing.feed(read(url).decode('utf-8'))
        if not listing.reports:
            raise ValueError('no CSData reports in listing')
        for day, link in listing.reports.items():
            if day <= through and day not in records:
                links.setdefault(day, link)
        url = listing.next

    def row(item):
        day, link = item
        try:
            return day, {'pct': parse_report(read(link), day), 'source': link}
        except Exception:
            return day, None

    missing = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for day, result in pool.map(row, sorted(links.items())):
            if result is None:
                missing.append(day)
            else:
                records[day] = result
    changed = records != old['days']
    if changed:
        write_json_atomic(path, {'schema': SCHEMA, 'days': dict(sorted(records.items()))}, ensure_ascii=False, separators=(',', ':'))
    return changed, through in records, missing

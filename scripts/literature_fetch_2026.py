"""Collect public research material and render the user's layout reference."""
import json
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen, Request
import re
from html import unescape
import pypdfium2 as pdfium

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1] / 'output' / 'literature_review_2026' / 'working'
ROOT.mkdir(parents=True, exist_ok=True)
URLS = {
 'quiz': 'https://www.mdpi.com/2076-3417/15/18/9976',
 'grading': 'https://www.mdpi.com/2076-3417/15/10/5683',
 'summary': 'https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2025.1604034/full',
 'paths': 'https://www.nature.com/articles/s41598-025-10497-x',
 'dropout': 'https://www.nature.com/articles/s41598-025-93918-1',
 'engagement': 'https://www.nature.com/articles/s41598-025-34871-x',
 'nature_index': 'https://www.nature.com/srep/about',
 'elsevier_index': 'https://www.sciencedirect.com/journal/computers-and-education-artificial-intelligence/about/insights',
}
def fetch(item):
 name, url = item
 try:
  with urlopen(Request(url, headers={'User-Agent':'Mozilla/5.0'}), timeout=45) as response:
   html = response.read().decode('utf-8')
  cleaned = re.sub(r'<(script|style|nav|footer|header)\b[^>]*>.*?</\1>', '', html, flags=re.S|re.I)
  text = unescape(re.sub(r'<[^>]+>', ' ', cleaned))
  text = re.sub(r'\s+', ' ', text)
  (ROOT / (name+'.txt')).write_text(text, encoding='utf-8')
  (ROOT / (name+'.html')).write_text(html, encoding='utf-8')
  return name, 200, len(text)
 except Exception as e: return name, str(e)

if '--reference' in sys.argv:
 pdf = pdfium.PdfDocument('C:/Users/yousu/Downloads/smart-campus-energy-merged-literature-review-v3.pdf')
 for i, page in enumerate(pdf):
  page.render(scale=1.5).to_pil().save(ROOT / f'reference_{i+1}.png')
 print('Reference rendered', len(pdf))
else:
 for result in ThreadPoolExecutor(max_workers=4).map(fetch, URLS.items()): print(result)

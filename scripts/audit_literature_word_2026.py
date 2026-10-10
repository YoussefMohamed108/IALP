"""Structural checks only; this does not claim native Word pagination QA."""
from pathlib import Path
from zipfile import ZipFile
import json
import sys
from lxml import etree
from docx import Document

sys.stdout.reconfigure(encoding='utf-8')
root=Path(__file__).resolve().parents[1]/'output'/'literature_review_2026'
docs=sorted(root.glob('*.docx'))
assert len(docs)==7
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
forbidden=['already exposed','current local model','PC hosted','temporary tunnel','actual deployed','demo users','we implemented']
report=[]
for path in docs:
 d=Document(path)
 text=' '.join(p.text for p in d.paragraphs)
 assert not any(s.lower() in text.lower() for s in forbidden),path
 assert d.paragraphs[0].style.name=='Title'
 assert d.styles['Title'].font.color.rgb is not None
 assert str(d.styles['Title'].font.color.rgb)=='000000'
 assert not d.styles['Title'].element.xpath('./w:pPr/w:pBdr')
 assert not d.paragraphs[0]._p.xpath('./w:pPr/w:pBdr')
 with ZipFile(path) as z:
  for name in z.namelist():
   if name.endswith('.xml') or name.endswith('.rels'):
    etree.fromstring(z.read(name))
  xml=etree.fromstring(z.read('word/document.xml'))
  linkcount=int(xml.xpath('count(//w:hyperlink)',namespaces=ns))
  assert linkcount>=3
 for table in d.tables:
  assert table.rows[0]._tr.xpath('./w:trPr/w:tblHeader')
  assert sum(c.width.inches for c in table.rows[0].cells)<7.061
 words=len(text.split())+sum(len(c.text.split()) for t in d.tables for row in t.rows for c in row.cells)
 entry={'file':path.name,'words':words,'tables':len(d.tables),'hyperlinks':linkcount,'editable_text':True,'valid_ooxml':True,'implementation_progress_references':False}
 report.append(entry)
 print(entry)
audit={'documents':report,'reference_pdf_pages_visually_inspected':5,'native_docx_page_render':'Unavailable: packaged renderer cannot find a bundled LibreOffice executable on Windows. No installed Word or connected Word session was found.','index_verification':'Official publisher journal coverage; not individual article accession exports.','checked':'2026-10-05'}
(root/'working'/'structural_audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
print('PASS Seven requested DOCX files; structural checks complete. Native pagination remains unverified.')

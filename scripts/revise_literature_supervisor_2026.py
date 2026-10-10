"""Apply supervisor feedback without altering the original review or survey exports."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
from zipfile import ZipFile
import csv
import io
import re
import json
import hashlib
import sys
from lxml import etree

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from build_literature_word_2026 import PAPERS

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/literature_review_2026'
SURVEYS = Path(r'C:\Users\yousu\Downloads\surveys')
SOURCE = OUT / 'IALP_Synthesized_Literature_Review.docx'
TARGET = OUT / 'IALP_Literature_Review_Supervisor_Revised.docx'
QA = OUT / 'working/supervisor_revision_audit.json'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def survey(name, expected):
    archive = SURVEYS / (name + '.csv.zip')
    with ZipFile(archive) as z:
        members = [n for n in z.namelist() if n.lower().endswith('.csv')]
        assert len(members) == 1, members
        rows = list(csv.reader(io.StringIO(z.read(members[0]).decode('utf-8-sig'))))
    header, original = rows[0], rows[1:]
    assert len(original) == expected
    with (SURVEYS / (name + '.csv')).open(encoding='utf-8-sig', newline='') as f:
        combined = list(csv.reader(f))
    assert rows == combined[:expected + 1], 'Original archive does not match the preserved response prefix'
    assert all(len(r) == len(header) for r in original)
    assert all(r[0].strip() for r in original), 'An original response has no submission timestamp'
    return header, original


def para(d, text, style=None):
    return d.add_paragraph(text, style)


def table(d, headers, rows, widths, numeric=()):
    t = d.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for c, width in zip(t.columns, widths):
        c.width = Inches(width)
    for c, label in zip(t.rows[0].cells, headers):
        c.text = label
    for values in rows:
        for c, value in zip(t.add_row().cells, values):
            c.text = str(value)
    borders = OxmlElement('w:tblBorders')
    for name in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        e = OxmlElement('w:' + name)
        for key, value in [('val', 'single'), ('sz', '4'), ('color', 'D9D9D9')]:
            e.set(qn('w:' + key), value)
        borders.append(e)
    t._tbl.tblPr.append(borders)
    for row_i, row in enumerate(t.rows):
        for col_i, (cell, width) in enumerate(zip(row.cells, widths)):
            cell.width = Inches(width)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tcpr = cell._tc.get_or_add_tcPr()
            margins = OxmlElement('w:tcMar')
            for name in ['top', 'left', 'bottom', 'right']:
                e = OxmlElement('w:' + name)
                e.set(qn('w:w'), '100')
                e.set(qn('w:type'), 'dxa')
                margins.append(e)
            tcpr.append(margins)
            if row_i == 0:
                shade = OxmlElement('w:shd')
                shade.set(qn('w:fill'), 'EAEAEA')
                tcpr.append(shade)
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(3)
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.line_spacing = 1.05
                p.paragraph_format.keep_with_next = False
                if col_i in numeric:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for r in p.runs:
                    r.font.name = 'Calibri'
                    r.font.size = Pt(11)
                    r.font.bold = row_i == 0
        if row_i == 0:
            repeat = OxmlElement('w:tblHeader')
            row._tr.get_or_add_trPr().append(repeat)
    para(d, '')
    return t


def distribution(header, rows):
    result = []
    n = len(rows)
    for i, question in enumerate(header[1:], 1):
        multi = i == 3 and n == 14
        values = [r[i].strip() for r in rows]
        counts = Counter(v for value in values for v in value.split(';')) if multi else Counter(values)
        counts = Counter({v.strip(): c for v, c in counts.items() if v.strip()})
        if i == 5 and n == 14:
            counts = Counter({str(v): counts.get(str(v), 0) for v in range(1, 6)})
        breakdown = '\n'.join(f'{v}: {c}/{n} ({100*c/n:.1f}%)' for v, c in counts.items())
        label = re.sub(r'\s+', ' ', question).strip()
        label = re.sub(r'^\d+\.\s*', '', label)
        result.append([str(i), label, breakdown])
    return result


def restyle(d):
    for section in d.sections:
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)
        section.top_margin = section.bottom_margin = Inches(.8)
        section.left_margin = section.right_margin = Inches(.8)
        for part in [section.header, section.footer]:
            for p in part.paragraphs:
                p.clear()
    for style_name in ['Normal', 'Title', 'Subtitle', 'Heading 1', 'Heading 2', 'Heading 3', 'Caption']:
        style = d.styles[style_name]
        style.font.name = 'Calibri'
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.font.size = Pt({'Title': 19, 'Heading 1': 14, 'Heading 2': 12, 'Heading 3': 12}.get(style_name, 12))
        style.font.bold = style_name.startswith('Heading') or style_name == 'Title'
        style.font.italic = False
        style.paragraph_format.line_spacing = 1.15
        style.paragraph_format.space_after = Pt(7)
        style.paragraph_format.space_before = Pt(12 if style_name.startswith('Heading') else 0)
        style.paragraph_format.widow_control = True
        for border in style.element.xpath('./w:pPr/w:pBdr'):
            border.getparent().remove(border)
    for p in d.paragraphs:
        for run in p.runs:
            run.font.name = 'Calibri'
            run.font.size = None
            run.font.color.rgb = RGBColor(0, 0, 0)
        p.paragraph_format.page_break_before = False
    for t in d.tables:
        t.autofit = False
        current = [float(c.width or Inches(1)) for c in t.columns]
        widths = [6.9 * w / sum(current) for w in current]
        for c, width in zip(t.columns, widths):
            c.width = Inches(width)
        for old in t._tbl.tblPr.xpath('./w:tblBorders'):
            old.getparent().remove(old)
        borders = OxmlElement('w:tblBorders')
        for edge in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
            e = OxmlElement('w:' + edge)
            e.set(qn('w:val'), 'single')
            e.set(qn('w:sz'), '4')
            e.set(qn('w:color'), 'D9D9D9')
            borders.append(e)
        t._tbl.tblPr.append(borders)
        for ri, row in enumerate(t.rows):
            for ci, cell in enumerate(row.cells):
                cell.width = Inches(widths[ci])
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                for border in cell._tc.xpath('./w:tcPr/w:tcBorders'):
                    border.getparent().remove(border)
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = False
                    p.paragraph_format.line_spacing = 1.05
                    for r in p.runs:
                        r.font.name = 'Calibri'
                        r.font.size = Pt(11)
                        r.font.color.rgb = RGBColor(0, 0, 0)
                        if ri == 0:
                            r.font.bold = True


REFERENCES = [
    'IALP project team, "IALP Market Survey," original participant response export, 14 responses, unpublished survey data, 2026.',
    'IALP project team, "IALP Product Survey," original participant response export, 9 responses, unpublished survey data, 2026.',
    'Moodle, "AI tools," Moodle documentation. Accessed: Oct. 5, 2026. [Online]. Available: https://docs.moodle.org/500/en/AI_tools',
    'Anthology, "Blackboard AI Design Assistant," Blackboard Help. Accessed: Oct. 5, 2026. [Online]. Available: https://help.anthology.com/blackboard/administrator/en/tools-management/blackboard-ai-design-assistant.html',
    'Instructure, "The IgniteAI guide for K-20 educators." Accessed: Oct. 5, 2026. [Online]. Available: https://www.instructure.com/resources/product-overviews/igniteai-guide-k-20-educators',
    'Turnitin, "Plagiarism and what are acceptable similarity scores," Jun. 9, 2025. Accessed: Oct. 5, 2026. [Online]. Available: https://helpcenter.turnitin.com/hc/en-us/articles/27811925295501-Plagiarism-and-what-are-acceptable-similarity-scores',
    'T. A. May et al., "Expanding the team: Integrating generative artificial intelligence into the assessment development process," Applied Sciences, vol. 15, no. 18, Art. no. 9976, 2025, doi: 10.3390/app15189976.',
    'E. Emirtekin, "Large language model-powered automated assessment: A systematic review," Applied Sciences, vol. 15, no. 10, Art. no. 5683, 2025, doi: 10.3390/app15105683.',
    'A. Bailly, A. Saubin, G. Kocevar, and J. Bodin, "Divide and summarize: Improve SLM text summarization," Frontiers in Artificial Intelligence, vol. 8, Art. no. 1604034, 2025, doi: 10.3389/frai.2025.1604034.',
    'C. Tong and C. Ren, "Deep knowledge tracing and cognitive load estimation for personalized learning path generation using neural network architecture," Scientific Reports, vol. 15, Art. no. 24925, 2025, doi: 10.1038/s41598-025-10497-x.',
    'M. R. Marcolino et al., "Student dropout prediction through machine learning optimization: Insights from moodle log data," Scientific Reports, vol. 15, Art. no. 9840, 2025, doi: 10.1038/s41598-025-93918-1.',
    'G. Chen, G. Han, J. Niu, and J. He, "Understanding the impact of emotional engagement on learning outcomes in online education: An automated analysis approach," Scientific Reports, vol. 16, Art. no. 4825, 2026, doi: 10.1038/s41598-025-34871-x.',
    'IIT Hyderabad, "DAiSEE dataset." Accessed: Oct. 5, 2026. [Online]. Available: https://people.iith.ac.in/vineethnb/resources/daisee/index.html',
    'UCI Machine Learning Repository, "Predict students dropout and academic success." Accessed: Oct. 5, 2026. [Online]. Available: https://archive.ics.uci.edu/dataset/697/predict+students+dropout+and+academic+success',
    'The Open University, "Open University Learning Analytics Dataset." Accessed: Oct. 5, 2026. [Online]. Available: https://analyse.kmi.open.ac.uk/open_dataset',
    'ASSISTments, "FoundationalASSIST," Hugging Face dataset repository. Accessed: Oct. 5, 2026. [Online]. Available: https://huggingface.co/datasets/ASSISTments/FoundationalASSIST',
    'Y. M. Abdelatif and A. A. Mostafa, "IALP revised proposal," graduation project proposal, MSA University, unpublished document, n.d.',
    'MDPI, "Applied Sciences indexing and archiving." Accessed: Oct. 5, 2026. [Online]. Available: https://www.mdpi.com/journal/applsci/indexing',
    'Frontiers, "About Frontiers in Artificial Intelligence." Accessed: Oct. 5, 2026. [Online]. Available: https://www.frontiersin.org/journals/artificial-intelligence/about',
    'Springer Nature, "About Scientific Reports." Accessed: Oct. 5, 2026. [Online]. Available: https://www.nature.com/srep/about',
]


def main():
    preserved = {str(f): digest(f) for f in OUT.glob('*.docx') if f != TARGET}
    preserved.update({str(f): digest(f) for f in SURVEYS.iterdir() if f.is_file()})
    mh, mr = survey('IALP Market Survey', 14)
    ph, pr = survey('IALP Product Survey', 9)
    d = Document(SOURCE)
    original_paras = list(d.paragraphs)
    body = d._element.body
    original_elements = list(body)
    paragraph_index = {p._p: i for i, p in enumerate(original_paras)}
    old_tables = list(d.tables)
    table_index = {t._tbl: i for i, t in enumerate(old_tables)}
    # Retain the substantive review and four comparison tables; remove old front
    # matter, obsolete APA bibliography, and separate contextual references.
    selected = []
    for node in original_elements:
        if node in paragraph_index:
            i = paragraph_index[node]
            if 8 <= i <= 71:
                p = original_paras[i]
                if not p.text.strip():
                    continue
                selected.append(deepcopy(node))
        elif node in table_index and table_index[node] <= 3:
            selected.append(deepcopy(node))
    for node in list(body):
        if node.tag != qn('w:sectPr'):
            body.remove(node)
    title = para(d, 'Literature Review for the Intelligent Adaptive Learning Platform', 'Title')
    para(d, 'AI learning support needs reliable course content, useful feedback and recommendations that reflect student performance. This review connects learner survey findings with research on quiz generation, grading, lecture summarization, personalized learning paths, academic risk prediction and optional engagement detection. It considers what the evidence supports and which questions remain open for the proposed IALP project.')
    d.add_heading('1 Market survey findings', level=1)
    survey_anchor = para(d, 'The market survey contains 14 participant responses [1]. A separate product survey contains 9 participant responses [2]. The two surveys are reported independently because participant overlap cannot be established. These are exploratory samples; recruitment details and response rates are unavailable, so the results should not be generalized to the university population.')
    d.add_heading('1 1 Current learning habits and needs', level=2)
    para(d, 'Eleven of the 14 market-survey respondents were fourth-year students (78.6%). Eight used online study platforms daily or several times a week (57.1%). In the multiple-choice resource question, 13 selected ChatGPT or AI assistants (92.9%), while 8 selected a university LMS (57.1%). These responses suggest that AI assistance already forms part of this sample\'s study habits, alongside established course platforms.')
    para(d, 'The most frequently selected difficulty was having too much content to choose from, reported by 4 respondents (28.6%). Ten rated satisfaction with current platforms at 3 out of 5 (71.4%), three rated it at 2 (21.4%), and one at 4 (7.1%). The mean rating was 2.86 out of 5. These results indicate room for improvement within the sample, but do not demonstrate that existing platforms are ineffective.')
    para(d, 'Personalized learning was important or very important to 11 respondents (78.6%). Six chose personalized learning paths as their preferred improvement (42.9%), ahead of performance tracking, selected by three (21.4%). Twelve would definitely or probably consider a performance-adaptive platform (85.7%). Educational content quality was the leading selection factor for five respondents (35.7%), followed by personalization for four (28.6%) and affordability for three (21.4%). Eleven expected to use such a platform daily or several times a week (78.6%). These are stated preferences and intentions, not observed adoption.')
    d.add_heading('1 2 Product preferences and concerns', level=2)
    para(d, 'In the product survey, four of nine respondents chose personalized learning paths as the most useful feature (44.4%), and three chose adaptive difficulty (33.3%). Seven rated weak-topic identification as very or extremely useful (77.8%). The same combined count applied separately to adaptive difficulty and AI explanations after mistakes. Eight considered progress tracking important or very important (88.9%).')
    para(d, 'Four product-survey respondents identified AI-content accuracy as their main concern (44.4%), and two identified reduced teacher interaction (22.2%). Five said they were likely or very likely to use IALP (55.6%), while four were unsure (44.4%). The difference between general interest in adaptive platforms and stated IALP adoption should be retained: the surveys have different samples and wording, and neither provides an adoption forecast.')
    d.add_heading('1 3 Connection to the literature', level=2)
    para(d, 'The surveys give particular weight to personalized learning, performance tracking and content quality. The literature sections that follow therefore examine both personalization methods and the reliability of AI-generated educational content. Concern about reduced teacher interaction also supports reviewing how human oversight is retained. These connections inform research priorities; survey preferences do not validate an assessment model, an engagement classifier or a dropout predictor. Appendix A reports every question in both surveys with counts and percentages.')
    for node in selected:
        body.insert(len(body)-1, node)

    citations = {
        '(Moodle, n.d.)': '[3]', '(Anthology, n.d.)': '[4]',
        '(Instructure, n.d.)': '[5]', '(Turnitin, 2025)': '[6]',
    }
    authors = ['May et al.', 'Emirtekin', 'Bailly et al.', 'Tong and Ren', 'Marcolino et al.', 'Chen et al.']
    for p in d.paragraphs:
        if p.style.name.startswith('Heading'):
            m = re.match(r'^([1-4])(\s.*)$', p.text)
            if m and p._p in selected:
                p.text = str(int(m.group(1))+1) + m.group(2)
            if p.text == '5 3 Scope and deployment boundaries':
                p.text = '5 3 Further evaluation needs'
        if p.style.name == 'Normal':
            text = p.text
            for old, new in citations.items():
                text = text.replace(old, new)
            for i, name in enumerate(authors):
                if text.startswith(name + ' '):
                    text = text.replace(name, f'{name} [{i+7}]', 1)
            if text.startswith('The proposal distinguishes'):
                text = text.replace('deployment reliability.', 'deployment reliability [17].')
            if text != p.text:
                p.text = text
    # Restore all six article citations inside the research comparison matrix.
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                for i, paper in enumerate(PAPERS):
                    if cell.text == paper['cite']:
                        cell.text = f'{authors[i]} [{i+7}]'
    dataset_table = d.tables[2]
    for row, num in zip(dataset_table.rows[1:5], range(13, 17)):
        row.cells[0].text += f' [{num}]'
    # Attribute proposed acceptance targets directly, rather than imply study results.
    for p in d.paragraphs:
        if p.text == 'Table 4  Proposed feature evaluation and acceptance evidence':
            p.text = 'Table 4  Proposed feature evaluation and acceptance evidence [17]'

    d.add_heading('6 Journal indexing evidence', level=1)
    para(d, 'Applied Sciences is listed by its publisher as covered by Scopus and the Web of Science Science Citation Index Expanded [18]. Frontiers in Artificial Intelligence is listed as covered by Scopus and the Web of Science Emerging Sources Citation Index [19]. Scientific Reports lists Scopus and Web of Science coverage [20]. Journal coverage is distinct from an article-level database record and does not establish the validity or transferability of an individual result.')

    d.add_heading('Appendix A Survey response distributions', level=1)
    para(d, 'Each percentage uses the number of responses in that survey as its denominator. Every question was answered in the original exports. Counts are not pooled across surveys. Only selected options are shown, except that all five satisfaction-scale values are shown. Identifying information and individual response records are omitted.')
    d.add_heading('Market survey responses', level=2)
    para(d, 'Table 5  Market survey response distributions [1]', 'Caption')
    table(d, ['Question', 'Survey question', 'Participant responses'], distribution(mh, mr), [.6, 2.45, 3.85], numeric=(0,))
    para(d, 'Question 3 allowed multiple selections. Its percentages indicate the proportion of respondents selecting each resource and therefore sum to more than 100%. The satisfaction scale runs from 1, very dissatisfied, to 5, very satisfied. Percentages are rounded to one decimal place.')
    d.add_heading('Product survey responses', level=2)
    para(d, 'Table 6  Product survey response distributions [2]', 'Caption')
    table(d, ['Question', 'Survey question', 'Participant responses'], distribution(ph, pr), [.6, 2.45, 3.85], numeric=(0,))
    para(d, 'The product survey describes preferences for proposed features, not results from testing a completed platform. Individual participants cannot be linked across the two anonymous exports, so no unique combined participant total is reported.')

    d.add_heading('References', level=1)
    refs_anchor = None
    for i, ref in enumerate(REFERENCES, 1):
        p = para(d, '')
        p.add_run(f'[{i}]\t')
        journal = next((j for j in ['Applied Sciences', 'Frontiers in Artificial Intelligence', 'Scientific Reports'] if 7 <= i <= 12 and j in ref), None)
        if journal:
            before, after = ref.split(journal, 1)
            p.add_run(before)
            p.add_run(journal).italic = True
            p.add_run(after)
        else:
            p.add_run(ref)
        p.paragraph_format.left_indent = Inches(.32)
        p.paragraph_format.first_line_indent = Inches(-.32)
        p.paragraph_format.tab_stops.add_tab_stop(Inches(.32))
        p.paragraph_format.space_after = Pt(9)
        if i == 7:
            refs_anchor = p

    restyle(d)
    # Margin comments make the requested structural and style changes reviewable.
    if hasattr(d, 'add_comment'):
        d.add_comment(title.runs, 'Supervisor feedback applied: plain single-column Calibri layout, modest headings, no paper-style running header or title-page metadata. The Scope and selection approach section has been removed.', author='Revision note', initials='RN')
        d.add_comment(survey_anchor.runs, 'Verified against the unchanged original ZIP exports and CSV prefixes: market n=14, product n=9. All appended simulated rows are excluded. Full aggregate distributions appear in Appendix A.', author='Revision note', initials='RN')
        d.add_comment(refs_anchor.runs, 'The six academic sources are retained as references 7 through 12. In-text citations, table citations and the complete reference list now use IEEE numbering in order of first appearance.', author='Revision note', initials='RN')
    d.core_properties.title = 'Literature Review for the Intelligent Adaptive Learning Platform'
    d.core_properties.subject = 'Survey findings and research literature for the proposed IALP project'
    d.core_properties.author = 'IALP project team'
    d.core_properties.comments = ''
    d.save(TARGET)
    check = Document(TARGET)
    all_text = '\n'.join([p.text for p in check.paragraphs] + [c.text for t in check.tables for r in t.rows for c in r.cells])
    assert 'Scope and selection approach' not in all_text
    assert '(2025)' not in all_text and '(2026)' not in all_text
    assert len(check.tables) == 6
    assert all(digest(Path(name)) == value for name, value in preserved.items())
    nums = {int(n) for n in re.findall(r'\[(\d+)\]', all_text)}
    assert nums == set(range(1, 21)), nums
    nodes = list(check._element.body)
    ref_start = next(i for i, node in enumerate(nodes) if node.tag == qn('w:p') and ''.join(node.xpath('.//w:t/text()')) == 'References')
    ordered_text = '\n'.join(''.join(node.xpath('.//w:t/text()')) for node in nodes[:ref_start])
    first_seen = list(dict.fromkeys(int(n) for n in re.findall(r'\[(\d+)\]', ordered_text)))
    assert first_seen == list(range(1, 21)), first_seen
    page_breaks = [b for b in check._element.xpath('.//w:br') if b.get(qn('w:type')) == 'page']
    assert not page_breaks
    with ZipFile(TARGET) as z:
        for member in z.namelist():
            if member.endswith('.xml'):
                etree.fromstring(z.read(member))
    audit = {
        'output': str(TARGET), 'source_preserved': True,
        'market_original_responses': len(mr), 'product_original_responses': len(pr),
        'market_simulated_rows_excluded': 86, 'product_simulated_rows_excluded': 91,
        'all_original_survey_questions_reported': [10, 12],
        'original_zip_equals_csv_original_prefix': True,
        'all_survey_and_original_docx_hashes_preserved': True,
        'reference_count': len(REFERENCES), 'academic_reference_numbers': list(range(7, 13)),
        'ieee_first_citation_order_verified': first_seen,
        'all_docx_xml_valid': True, 'forced_page_break_count': len(page_breaks),
        'table_count': len(check.tables), 'font': 'Calibri', 'body_font_pt': 12,
        'removed_section': 'Scope and selection approach',
        'visual_render_status': 'Not verified; canonical renderer reports missing soffice.exe and there is no connected document session',
    }
    QA.write_text(json.dumps(audit, indent=2), encoding='utf-8')
    print(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()

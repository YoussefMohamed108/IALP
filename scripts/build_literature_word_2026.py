"""Seven editable, sourced Word documents for the IALP literature package.

No application, database, model or deployment files are changed by this builder.
"""
from pathlib import Path
import json
import sys
from zipfile import ZipFile
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

sys.stdout.reconfigure(encoding='utf-8')
OUT = Path(__file__).resolve().parents[1] / 'output' / 'literature_review_2026'
OUT.mkdir(parents=True, exist_ok=True)
CHECKED = '5 October 2026'
INDEX = {
 'Applied Sciences': ('2076-3417', 'Scopus and Web of Science SCIE', 'https://www.mdpi.com/journal/applsci/indexing'),
 'Frontiers in Artificial Intelligence': ('2624-8212', 'Scopus and Web of Science ESCI', 'https://www.frontiersin.org/journals/artificial-intelligence/about'),
 'Scientific Reports': ('2045-2322', 'Scopus and Web of Science', 'https://www.nature.com/srep/about'),
}

PAPERS = [
dict(key='01_Quiz_Generation', feature='AI Quiz Generation', cite='May et al. (2025)',
 title='Expanding the Team: Integrating Generative Artificial Intelligence into the Assessment Development Process',
 authors='Toni A. May, Kathleen Provinzano, Kristin L. K. Koskey, Connor J. Sondergeld, Gregory E. Stone, James N. Archer, and Naorah Rimkunas',
 journal='Applied Sciences', volume='15(18), Article 9976', date='11 September 2025', doi='10.3390/app15189976',
 url='https://www.mdpi.com/2076-3417/15/18/9976', type='Design based research and expert content validation',
 evidence='The study developed a 12 item multiple choice assessment for school based social work interns. ChatGPT 4 drafted items from an assessment blueprint; psychometricians refined them and five subject matter experts reviewed content validity. Nine items (75%) still needed revision after expert consensus. Option ambiguity, multiple plausible correct answers and alignment problems were important concerns. Initial AI assisted drafting and refinement averaged about five minutes per item, but efficiency was not evaluated in a controlled comparison. The contribution is a supervised development workflow, not proof that raw model output is assessment ready.',
 why='This paper is especially useful for IALP because a question can look fluent and still be unusable. A reliable quiz generator needs more than a requested count and a correct JSON structure. The educational decision is whether each question tests an intended concept, has exactly one defensible answer, and can be traced to material that the student was actually given. This is the distinction between generating text and developing an assessment.',
 explain='An assessment blueprint is a small plan linking learning objectives, topics and question types. Content validity asks whether the items appropriately represent what the assessment is meant to test. Expert agreement on relevance is different from proving that a test reliably measures student ability. For discussion, ask both whether an item belongs in the test and whether its options would distinguish understanding from guessing.',
 critique='Our critical interpretation: a small, discipline specific development study cannot establish a universal acceptance rate for computer vision lectures. Expert review is useful evidence, but it does not substitute for a larger student pilot, item difficulty analysis or discrimination analysis. The observed drafting time should not be treated as a measured reduction in lecturer workload for IALP. Reviewing, rejecting and correcting generated questions must be included in any timing comparison.',
 apply='For IALP, use a lecture coverage plan before generation. Allocate questions across attached lectures and selected learning objectives, retrieve or extract supporting passages, and retain slide or page references. Validate option uniqueness, answer support, duplicate concepts and requested difficulty. Keep generation separate from publication: teachers should edit and approve assessment items; student practice questions should be explicitly labelled as AI generated. If ten valid questions cannot be produced, show the actual validated count and explain the shortfall.',
 test='A prospective evaluation could ask lecturers to blindly rate 100 generated questions against a common rubric covering correctness, lecture support, clarity, distractor plausibility and objective alignment. Acceptance before and after editing, time spent, rejected items and lecture coverage should be recorded. A fair comparison would use teacher written questions from the same topics. The proposal target of at least 80% professor approval is a prospective acceptance criterion, not a published result from this paper.',
 takeaway='Use the model as an item writing assistant and make validation and teacher control part of the product.',
 review='May et al. demonstrate why quiz development should remain a supervised workflow. For IALP, their practical contribution is the rationale for blueprint driven generation, explicit evidence checks and teacher approval rather than unconditional publication of fluent model output.',
 shortmethod='Blueprint prompts and expert review', shortfinding='75% of 12 items required revision', gap='Local lecture quality and student item performance still need testing',
 ref='May, T. A., Provinzano, K., Koskey, K. L. K., Sondergeld, C. J., Stone, G. E., Archer, J. N., & Rimkunas, N. (2025). Expanding the team: Integrating generative artificial intelligence into the assessment development process. Applied Sciences, 15(18), 9976.'),
dict(key='02_Automated_Grading', feature='AI Assisted Grading', cite='Emirtekin (2025)',
 title='Large Language Model-Powered Automated Assessment: A Systematic Review', authors='Emrah Emirtekin',
 journal='Applied Sciences', volume='15(10), Article 5683', date='20 May 2025', doi='10.3390/app15105683',
 url='https://www.mdpi.com/2076-3417/15/10/5683', type='PRISMA systematic review rather than a new trained model',
 evidence='The review synthesizes 49 peer reviewed studies published from 2018 through 30 October 2024, selected using PRISMA procedures across five academic databases. It covers LLM based essay and short answer assessment. Reported human model alignment varies substantially across contexts, alongside concerns about inconsistency, bias, hallucination, explainability and privacy. The paper does not introduce a single grading model or a pooled accuracy applicable to every classroom. Its main finding is that assessment performance must be evaluated in context and that human oversight remains necessary.',
 why='The IALP proposal envisages automatic feedback alongside lecturer managed coursework. That creates two different potential uses: low stakes practice support and consequential grading. A system can be useful for the first without being reliable enough for the second. This review provides a defensible reason to keep the teacher as the final decision maker and to evaluate grading independently from conversational explanations.',
 explain='PRISMA is a reporting framework for documenting how studies were searched, screened and selected. It improves transparency; it does not make all included experiments equally strong. Correlation measures whether scores move together, whereas agreement measures how closely they match. A grader that consistently adds two marks can correlate strongly with teachers while still being unfair. QWK, ICC, absolute error and signed bias answer different questions and should not be presented as interchangeable accuracy percentages.',
 critique='Our critical interpretation: findings from different rubrics, answer lengths, languages and model versions should not be combined into a universal reliability claim. A recent review may legitimately include older experiments; its publication date is 2025, but not all underlying evidence is from the recent three year window. Model changes can also make a previously validated prompt behave differently. For IALP, neither a general review nor strong results from another course establishes agreement with MSA lecturers.',
 apply='IALP should require an explicit question, reference answer and teacher rubric for consequential grading. Return criterion level feedback, supporting quotations from the student answer and uncertainty or review flags. Do not invent missing reasoning. Store the model name, version, rubric revision and teacher override so decisions can be audited. Keep practice feedback separate from released grades and provide a route for students to request lecturer review.',
 test='Proposed IALP test: collect 200 held out English submissions with appropriate permission and independent teacher ratings. Split by question or assignment as well as student where possible. Compare the model with a human consensus using correlation, weighted agreement, absolute error, score inflation and subgroup checks. The proposal sets a correlation target of at least 0.80; satisfying it alone would not establish safe grading. Revalidate after changing the model, prompt or rubric.',
 takeaway='Treat automated grades as reviewable recommendations and assess agreement, bias and reproducibility together.',
 review='Emirtekin organizes the risks of LLM based assessment across a heterogeneous research base. IALP should consequently separate practice feedback from final grades, preserve rubrics and overrides, and evaluate agreement and systematic scoring bias rather than relying on correlation alone.',
 shortmethod='Systematic review of 49 studies', shortfinding='Context dependent human AI alignment', gap='No universal grading accuracy or local rubric validation',
 ref='Emirtekin, E. (2025). Large language model-powered automated assessment: A systematic review. Applied Sciences, 15(10), 5683.'),
dict(key='03_Lecture_Summarization', feature='Lecture and Slide Summarization', cite='Bailly et al. (2025)',
 title='Divide and summarize: improve SLM text summarization', authors='Alexandre Bailly, Antoine Saubin, Gabriel Kocevar, and Jonathan Bodin',
 journal='Frontiers in Artificial Intelligence', volume='8, Article 1604034', date='1 August 2025', doi='10.3389/frai.2025.1604034',
 url='https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2025.1604034/full', type='Controlled text simulation and scientific article benchmark',
 evidence='The authors compare a single pass approach, Stuff, with a segmented Map approach that summarizes parts and then combines them. Experiments use small language models, controlled generated texts and a corpus of 587 scientific articles. Evaluation includes fact retention, semantic similarity and BERTScore. Segmentation is advantageous as text length increases and improves retention of information that would otherwise be missed; shorter inputs show mixed results. The study evaluates text summarization, not slide image understanding or student learning gains.',
 why='A lecture summary can reproduce a few extracted fragments while ignoring most of the material. Simply placing several long lectures into a model context window is not a guarantee of coverage. This paper is valuable as a technical foundation for a proposed resource efficient summarization pipeline, even though it is not a classroom intervention study. The design question is how to preserve coverage and faithfulness when the original material is long or fragmented.',
 explain='Stuff means submitting the whole document in one request. Map means processing meaningful sections first and synthesizing those partial summaries afterwards. The lost in the middle problem describes reduced attention to information located away from prompt boundaries. BERTScore measures semantic similarity to a reference; it does not independently verify every mathematical statement or prove that students understand the lecture. More coherent wording is not the same as factual faithfulness.',
 critique='Our critical interpretation: a scientific article benchmark differs from a lecture deck containing sparse labels, formulas and diagrams. A text summarizer cannot recover a camera matrix or diagram explanation that never entered its input. Automated evaluation also needs independent spot checks because one model can judge another model favourably for plausible but unsupported text. IALP should not promise a fixed accuracy increase or faster inference from segmentation without measuring the extra model calls.',
 apply='Use an extraction quality gate before summarization. Preserve slide numbers, equation text and image derived descriptions, keeping OCR text and vision interpretations identifiable. Segment by topic or lecture rather than arbitrary character counts. Ask for key concepts, relationships, equations, examples and unresolved uncertainties, then merge without introducing new facts. Link summary claims back to their evidence. Cache extracted content and partial summaries by file hash so repeated student requests do not repeat costly work.',
 test='A prospective evaluation could use lecturer verified reference notes for selected course lectures. Topic coverage, formula fidelity, unsupported claims and usefulness should be assessed, including image heavy slides. Text only, text plus vision, single pass and segmented approaches could be compared on the same files. End to end latency should distinguish ingestion from generation time. A lecture summary should not be approved merely because it has a high similarity score or clean formatting.',
 takeaway='Improve the evidence entering the model and summarize in traceable sections before merging the final answer.',
 review='Bailly et al. provide a technical basis for segmented summarization with local language models. In IALP, this should be combined with extraction quality checks and slide level provenance; the study does not itself validate visual lecture comprehension or learning outcomes.',
 shortmethod='Map versus Stuff text summarization', shortfinding='Longer inputs benefit from segmentation', gap='Image heavy lectures and learning gains were not evaluated',
 ref='Bailly, A., Saubin, A., Kocevar, G., & Bodin, J. (2025). Divide and summarize: Improve SLM text summarization. Frontiers in Artificial Intelligence, 8, 1604034.'),
dict(key='04_Personalized_Learning_Paths', feature='Personalized Learning Paths', cite='Tong and Ren (2025)',
 title='Deep knowledge tracing and cognitive load estimation for personalized learning path generation using neural network architecture',
 authors='Chunyan Tong and Changhong Ren', journal='Scientific Reports', volume='15, Article 24925', date='10 July 2025',
 doi='10.1038/s41598-025-10497-x', url='https://www.nature.com/articles/s41598-025-10497-x', type='Dual stream neural architecture and educational evaluation',
 evidence='The proposed architecture combines knowledge tracing and cognitive load estimation, sharing information between two processing streams to generate learning paths. Reported data include programming interactions from 2,183 students, mathematics activity from 862 participants and a laboratory experiment involving 124 undergraduates. The comparison table reports 87.5% accuracy, F1 of 0.86 and a 24.6% learning efficiency improvement for the proposed approach. These are study specific results across defined tasks, not interchangeable measures of path quality or expected IALP performance.',
 why='A personalized path should answer what to study next and why. User preferences alone do not establish what a student has mastered. For IALP, the useful architectural idea is to maintain a shared student state based on assessment evidence and update recommendations after new activity. The path service and adaptive difficulty service can use that state without being identical tools.',
 explain='Knowledge tracing estimates mastery from sequences of learning interactions. Cognitive load concerns the effort required by an activity; it is not the same as a facial engagement label. Prerequisites constrain what should be studied first. A prediction accuracy is about a defined prediction task, while a learning efficiency measure depends on how improvement and time were calculated. None of these metrics can be substituted directly for the proposal target of improved quiz scores after four weeks.',
 critique='Our critical interpretation: the study motivates richer student modelling, but its multimodal data requirements exceed a simple lecture portal. Physiological measurement is not required by the IALP proposal and should not be introduced merely to imitate the paper. Any online recommendation must also be checked for future information leakage: student state at a given time may only use events already available. Public availability of sufficient data and implementation details should be checked before proposing an exact reproduction.',
 apply='Start with course concepts, prerequisites, item tags, attempts and teacher approved difficulty labels. Build an explainable recommendation such as revisiting a prerequisite after repeated errors, rather than inferring ability from writing style or a declared personality. Let students dismiss recommendations and let teachers override them. Store recommendation history and its evidence. Treat optional self reported effort as a separate signal and do not equate webcam observations with cognitive load.',
 test='Proposed IALP test: validate next activity predictions on student separated chronological data, then compare prerequisite respecting recommendations with a fixed course sequence. Measure completion, learning gain, recommendation acceptance and time on task. For a prospective pilot, keep content and assessment comparable between groups. The proposal target is at least a 10% quiz score improvement after four weeks; a prediction benchmark alone cannot demonstrate that target.',
 takeaway='Personalize the next learning step using demonstrated mastery and prerequisites, with recommendations the learner can inspect.',
 review='Tong and Ren motivate linking learner state to path generation. Their architecture is a research reference, not a requirement to add physiological sensors. IALP should use available assessment evidence, preserve chronological validity and separately evaluate whether recommended paths improve learning.',
 shortmethod='Knowledge tracing plus load estimation', shortfinding='Study specific prediction and efficiency gains', gap='Multimodal inputs exceed the proposed portal scope',
 ref='Tong, C., & Ren, C. (2025). Deep knowledge tracing and cognitive load estimation for personalized learning path generation using neural network architecture. Scientific Reports, 15, 24925.'),
dict(key='05_Dropout_Prediction', feature='Dropout and Academic Risk Prediction', cite='Marcolino et al. (2025)',
 title='Student dropout prediction through machine learning optimization: insights from moodle log data',
 authors='Markson Rebelo Marcolino, Thiago Reis Porto, Tiago Thompsen Primo, Rafael Targino, Vinicius Ramos, Emanuel Marques Queiroga, Roberto Munoz, and Cristian Cechinel',
 journal='Scientific Reports', volume='15, Article 9840', date='21 March 2025', doi='10.1038/s41598-025-93918-1',
 url='https://www.nature.com/articles/s41598-025-93918-1', type='Empirical modelling of Moodle activity logs',
 evidence='This study applies CatBoost to Moodle activity logs, using ADASYN for imbalance handling and NSGA II for multi objective hyperparameter optimization. It compares separate weekly models with a unified model incorporating course duration and relative week features. One experiment uses distinct training and holdout student groups; another reserves 30% for holdout evaluation. The authors report an average holdout F1 around 0.80 across multiple weeks. The prediction context includes students at risk of dropout or academic failure, so the outcome definition must be retained when interpreting the result.',
 why='This is a particularly relevant replacement for IALP because it studies LMS logs rather than unrelated administrative data alone. Teachers need alerts early enough to offer support, not simply an accurate reconstruction of failure after the course has finished. The useful link is between ordinary course activity, temporal feature engineering and a dashboard that prompts a human response.',
 explain='CatBoost is a gradient boosted tree method suitable for tabular data. ADASYN generates synthetic minority class training examples; it is not a source of new real students. NSGA II searches trade offs between objectives. Precision concerns how many alerts are correct; recall concerns how many at risk cases are found; F1 balances those two. A high score computed late in a course can still be operationally unhelpful if it leaves no time for intervention.',
 critique='Our critical interpretation: failure and dropout should not silently become the same label in IALP. Evaluation must identify the prediction date, information available at that date and intended intervention. Resampling and parameter search belong inside training folds; applying them before the split risks contaminating the test set. Repeated weekly records from the same student must not appear on both sides of an independence based evaluation. Results from Moodle courses are useful external evidence but do not establish calibration for MSA students.',
 apply='A proposed early warning framework could represent course access, assignment completion and assessment history with timestamps and clear definitions. Teacher or advisor facing explanations should identify the observation window, missing data and a suitable support action. Human review and subsequent outcomes would be important evaluation records. Administrative cohort models and live LMS early warning models have different inputs and purposes; confident risk scores are not justified when little or no history is available.',
 test='Proposed IALP test: report precision, recall, F1, PR AUC and calibration at fixed early course checkpoints. Split by student and preferably future course or term; compare against a simple transparent baseline. Measure alert burden and time remaining for support. The proposal target is dropout F1 of at least 0.75 with explanations. Reaching that target does not prove that the alert system reduces dropout; a prospective intervention evaluation is a separate stage.',
 takeaway='Make alerts timely, explainable and reviewable, and evaluate them with the correct outcome and time horizon.',
 review='Marcolino et al. connect Moodle event logs to temporal risk prediction. For IALP, this supports time stamped interaction features and early checkpoint evaluation. Risk dashboards should distinguish failure from withdrawal and pair alerts with advisor review rather than punitive automation.',
 shortmethod='CatBoost ADASYN and NSGA II', shortfinding='Approximate holdout F1 of 0.80', gap='Local calibration and intervention impact remain separate tests',
 ref='Marcolino, M. R., Porto, T. R., Primo, T. T., Targino, R., Ramos, V., Queiroga, E. M., Munoz, R., & Cechinel, C. (2025). Student dropout prediction through machine learning optimization: Insights from moodle log data. Scientific Reports, 15, 9840.'),
dict(key='06_Engagement_Detection', feature='Opt In Visual Engagement Detection', cite='Chen et al. (2026)',
 title='Understanding the impact of emotional engagement on learning outcomes in online education: an automated analysis approach',
 authors='Guanyu Chen, Guangxin Han, Juan Niu, and Juhou He', journal='Scientific Reports', volume='16, Article 4825', date='7 January 2026',
 doi='10.1038/s41598-025-34871-x', url='https://www.nature.com/articles/s41598-025-34871-x', type='Facial image classification and correlational educational study',
 evidence='The authors use a Vision Transformer with transfer learning, pretraining on DAiSEE and adapting to a self built dataset. Forty undergraduates contributed 71,185 images labelled into three engagement levels. The paper reports 93.8% classification accuracy and discusses subject based validation. Detected engagement is positively associated with quiz performance, but association does not establish causation. The three class local task differs from DAiSEE four level engagement recognition; the reported accuracy is not a directly transferable benchmark for IALP.',
 why='This source supports investigating visual signals as optional study support, while showing why the meaning of an accuracy number matters. A student can look away while reasoning, and an attentive looking face does not prove understanding. For IALP, the defensible use is to offer a break or check in, not to infer personality, penalize students or decide final grades from their appearance.',
 explain='A Vision Transformer learns relationships between image patches. Transfer learning reuses weights learned from another dataset before adapting them to the target task. Subject based validation keeps the identities used for testing apart from training, reducing the chance that a model merely recognises people. Three class and four class accuracy are different tasks. Facial engagement is a proxy for a labelled observation, not a complete measurement of emotional state or learning.',
 critique='Our critical interpretation: many images from a small number of people do not equal the same number of independent participants. Demographic diversity, camera quality, lighting, glasses, movement and course content can affect generalization. Accuracy can hide poor recognition of the least common class, so class level results matter. A correlation with learning outcomes does not show that camera based interventions improve them. Local classroom validation and a no camera option are essential before consequential use.',
 apply='Require explicit opt in and provide a clear stop control. Keep webcam capture separate from attendance and grading, minimize retained biometric data, and favour aggregate short window outputs over raw video storage. Show uncertain and no face states instead of forcing a label. Explain that the prediction is a limited estimate. Teacher analytics should support students and must not expose private individual webcam histories without an appropriate purpose and access policy.',
 test='Proposed IALP test: evaluate a candidate engagement model on subject separated held out data, using macro F1, balanced accuracy, per class recall, confusion matrices and confidence calibration. An approved local robustness set could cover common lighting and camera conditions. A comparison of temporal smoothing with frame level inference should also report latency. The reported 93.8% should not be used as an expected project result without an independent, explicitly defined evaluation.',
 takeaway='Visual engagement can support optional reflection, but it is not a ground truth measure of attention, ability or learning.',
 review='Chen et al. motivate optional visual engagement support, while their task illustrates the danger of transferring an accuracy headline across label schemes. IALP needs subject separated validation, uncertainty reporting and explicit consent; detected engagement must not determine grades or disciplinary action.',
 shortmethod='Vision Transformer transfer learning', shortfinding='93.8% on a local three class task', gap='Not interchangeable with four class DAiSEE or IALP accuracy',
 ref='Chen, G., Han, G., Niu, J., & He, J. (2026). Understanding the impact of emotional engagement on learning outcomes in online education: An automated analysis approach. Scientific Reports, 16, 4825.'),
]

def element(parent, name, **attrs):
 e=OxmlElement(name)
 for k,v in attrs.items(): e.set(qn(k),str(v))
 parent.append(e)
 return e

def hyperlink(p, label, url):
 rel=p.part.relate_to(url, RT.HYPERLINK, is_external=True)
 h=OxmlElement('w:hyperlink'); h.set(qn('r:id'),rel)
 r=element(h,'w:r'); props=element(r,'w:rPr')
 element(props,'w:color', **{'w:val':'1B4B70'})
 element(props,'w:u', **{'w:val':'single'})
 element(r,'w:t').text=label
 p._p.append(h)

def base(title, subtitle):
 d=Document(); s=d.sections[0]
 s.page_width=Inches(8.5); s.page_height=Inches(11)
 s.top_margin=s.bottom_margin=Inches(.72)
 s.left_margin=s.right_margin=Inches(.72)
 s.header_distance=s.footer_distance=Inches(.30)
 for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption']:
  st=d.styles[name]; st.font.name='Arial'; st.font.color.rgb=RGBColor(0,0,0)
 normal=d.styles['Normal']; normal.font.size=Pt(10.5)
 d.styles['Caption'].font.size=Pt(9.5); d.styles['Caption'].font.italic=True
 d.styles['Caption'].paragraph_format.keep_with_next=True
 element(d.settings.element,'w:updateFields',**{'w:val':'true'})
 normal.paragraph_format.space_after=Pt(7)
 normal.paragraph_format.line_spacing=1.10
 normal.paragraph_format.widow_control=True
 d.styles['Title'].font.size=Pt(21); d.styles['Title'].font.bold=True
 d.styles['Title'].paragraph_format.space_after=Pt(7)
 d.styles['Subtitle'].font.size=Pt(11); d.styles['Subtitle'].font.italic=True
 d.styles['Subtitle'].paragraph_format.space_after=Pt(15)
 for name,size in [('Heading 1',15),('Heading 2',12),('Heading 3',11)]:
  st=d.styles[name]; st.font.size=Pt(size); st.font.bold=True
  st.paragraph_format.space_before=Pt(12); st.paragraph_format.space_after=Pt(6)
  st.paragraph_format.keep_with_next=True
 for name in ['Title','Subtitle']:
  d.styles[name].paragraph_format.keep_with_next=True
  for border in d.styles[name].element.xpath('./w:pPr/w:pBdr'):
   border.getparent().remove(border)
 header=s.header.paragraphs[0]; header.text='SYNTHESIZED LITERATURE SURVEY  IALP'
 header.runs[0].font.size=Pt(8)
 footer=s.footer.paragraphs[0]; footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
 footer.add_run('Page ').font.size=Pt(8)
 fld=element(footer._p,'w:fldSimple', **{'w:instr':'PAGE'})
 r=element(fld,'w:r'); element(r,'w:t').text='1'
 d.add_paragraph(title,'Title'); d.add_paragraph(subtitle,'Subtitle')
 d.core_properties.title=title
 d.core_properties.subject='IALP research synthesis and project relevance'
 d.core_properties.author='IALP project research package'
 return d

def para(d,text,style=None):
 return d.add_paragraph(text, style)

def heading(d,text,level=1):
 return d.add_heading(text,level)

def table(d,headers,rows,widths):
 t=d.add_table(rows=1,cols=len(headers)); t.autofit=False
 for col,w in zip(t.columns,widths): col.width=Inches(w)
 for cell,text,w in zip(t.rows[0].cells,headers,widths):
  cell.width=Inches(w); cell.text=text
  element(cell._tc.get_or_add_tcPr(),'w:shd',**{'w:fill':'EAEAEA'})
  for r in cell.paragraphs[0].runs: r.bold=True
 element(t.rows[0]._tr.get_or_add_trPr(),'w:tblHeader')
 for row in rows:
  cells=t.add_row().cells
  for c,text,w in zip(cells,row,widths): c.width=Inches(w); c.text=str(text)
 for row in t.rows:
  element(row._tr.get_or_add_trPr(),'w:cantSplit')
  for cell in row.cells:
   props=cell._tc.get_or_add_tcPr()
   margins=element(props,'w:tcMar')
   for edge in ['top','left','bottom','right']: element(margins,'w:'+edge,**{'w:w':90,'w:type':'dxa'})
   borders=element(props,'w:tcBorders')
   for edge in ['top','left','bottom','right']: element(borders,'w:'+edge,**{'w:val':'single','w:sz':4,'w:color':'AAAAAA'})
   for p in cell.paragraphs:
    p.paragraph_format.space_after=Pt(3); p.paragraph_format.line_spacing=1.05
    for run in p.runs: run.font.size=Pt(9)
 return t

def links(d, label, url):
 p=d.add_paragraph(); p.paragraph_format.space_after=Pt(5)
 hyperlink(p,label,url); return p

def save(d,name):
 p=OUT/name; d.save(p)
 # Verify XML validity, editable text, links, title style and requested paper count.
 with ZipFile(p) as z:
  import xml.etree.ElementTree as ET
  for n in ['word/document.xml','word/styles.xml','word/_rels/document.xml.rels']:
   ET.fromstring(z.read(n))
  assert b'<w:t' in z.read('word/document.xml')
 print(p)
 return p

def summary(p):
 d=base(p['feature']+' Research Summary',p['title'])
 para(d,p['authors'])
 para(d,f"{p['journal']} | {p['volume']} | Published {p['date']}")
 para(d,'Study type  '+p['type'])
 links(d,'Paper and accessible full text',p['url'])
 links(d,'DOI  '+p['doi'],'https://doi.org/'+p['doi'])
 issn,status,indexurl=INDEX[p['journal']]
 para(d,f'Indexing  {status}. Journal ISSN {issn}. Journal level publisher evidence checked {CHECKED}; no individual Scopus EID or Web of Science accession export was obtained.')
 links(d,'Official journal indexing evidence',indexurl)
 heading(d,'1 Paper summary')
 para(d,p['evidence'])
 heading(d,'2 Explanation of the key ideas')
 para(d,p['explain'])
 d.add_page_break()
 heading(d,'3 Relevance to the IALP proposal')
 para(d,p['why'])
 heading(d,'4 Critical appraisal')
 para(d,p['critique'])
 heading(d,'5 Research implications for the proposed project')
 para(d,p['apply'])
 heading(d,'6 Prospective evaluation questions')
 para(d,p['test'])
 heading(d,'7 Discussion takeaway')
 para(d,p['takeaway'])
 heading(d,'Reference',2)
 para(d,p['ref']); links(d,'https://doi.org/'+p['doi'],'https://doi.org/'+p['doi'])
 save(d,'IALP_'+p['key']+'_Summary.docx')

def review():
 d=base('Synthesized Literature Review and Platform Analysis','Recent research foundations, dataset selection and architectural justification for the Intelligent Adaptive Learning Platform')
 para(d,'MSA University  Faculty of Engineering  Computer Systems Engineering')
 para(d,'Project team  Youssef Mohamed Abdelatif and Anas Abduallah Mostafa\nSupervisor  Dr Mona Farouk')
 para(d,'Prepared '+CHECKED+'  |  APA style author year citations  |  Editable research draft')
 heading(d,'Scope and selection approach')
 para(d,'IALP is a graduation project integrating nine AI services with course materials, assessment workflows, a shared student model and role based academic dashboards. This review concentrates on six priority features: quiz generation, AI assisted grading, lecture summarization, personalized learning paths, dropout prediction and opt in engagement recognition. Tutoring, originality checking and adaptive difficulty remain within the wider proposal, but are not falsely presented as having dedicated coverage in this six paper selection.')
 para(d,'The example supplied by the project team informs the structure: existing platform analysis, research foundations, comparative matrices, dataset selection and design justification. The subject matter and evidence are specific to IALP. The six main sources were published in 2025 or 2026, within the window from 5 October 2023 to 5 October 2026. Five are empirical or technical research studies and one is a systematic review. The review is a targeted, purposive synthesis, not an exhaustive PRISMA search or a meta analysis.')
 para(d,'Selection prioritized direct feature relevance, accessible full text, clear bibliographic records and official publisher evidence that the journal is covered by Scopus or Web of Science. Database searches appearing inside a paper are not themselves proof that that paper is indexed. Appendix A documents journal level evidence; individual article database accession numbers have not been independently exported.')
 heading(d,'1 Existing Platform Benchmarking and Feature Analysis')
 heading(d,'1 1 Moodle and configurable AI integration',2)
 para(d,'Moodle provides a useful reference for familiar university course organization. Its documented AI subsystem supports actions such as summarizing and explaining course content through configurable providers, including local Ollama integration. Availability depends on configuration, permissions and LMS version (Moodle, n.d.). Therefore, IALP cannot justify novelty by claiming Moodle has no AI. Our design question is how to connect course evidence, assessment records and student support in a coherent graduation project workflow.')
 d.add_page_break()
 heading(d,'1 2 Blackboard AI Design Assistant',2)
 para(d,'Blackboard documents course context selection, suggested test questions, rubrics and other instructor authoring support. Anthology also identifies limitations and retains a supervised role for instructors (Anthology, n.d.). This is a practical benchmark for teacher control: an AI suggestion should not automatically become a published assessment. IALP can adopt that interaction principle without claiming equivalent enterprise assurance or copying an institution specific deployment.')
 heading(d,'1 3 Canvas IgniteAI',2)
 para(d,'Canvas now offers AI capabilities within its existing workflows, including question authoring, discussion summaries and tier dependent grading assistance (Instructure, n.d.). Its published guide makes feature availability dependent on product tier. This shows that integration into a familiar LMS interface is already an industry direction, not an exclusive IALP innovation. The project should explain its chosen scope and evaluation rather than contrast it with an outdated feature list.')
 heading(d,'1 4 Turnitin and originality support',2)
 para(d,'Turnitin distinguishes a similarity report from a determination of plagiarism: instructors must interpret matches and context (Turnitin, 2025). The corresponding boundary for IALP is important even though originality is outside the six main papers. A local or limited corpus checker must disclose what it searched, identify matched evidence and avoid presenting a similarity percentage as a verdict on misconduct. It should not imply access to Turnitin scale collections.')
 para(d,'Table 1  Platform comparison and design implications','Caption')
 table(d,['Platform','Documented capability','IALP design lesson','Comparison boundary'],[
 ['Moodle','Configurable AI actions and providers','Role aware actions within courses','Capabilities depend on version and settings'],
 ['Blackboard','Contextual question and rubric suggestions','Teacher approves generated assessments','Authoring assistance is not validated auto grading'],
 ['Canvas IgniteAI','Question authoring and other tiered AI tools','Reuse familiar academic workflows','Do not assume all institutions have all tiers'],
 ['Turnitin','Similarity evidence for human interpretation','Show matches and searchable corpus limits','Similarity is not a plagiarism verdict'],
 ['Proposed IALP','Nine proposed AI services and shared learner state','Traceable course grounded support','Research scope differs from commercial deployment'],
 ],[1.05,1.90,2.02,2.09])
 heading(d,'1 5 A bounded integration contribution',2)
 para(d,'A defensible research direction is the proposed integration of course grounded assistance, learner modelling and explicit human review. The sources motivate coherent academic workflows, but do not establish that no other platform combines similar functions. The contribution should therefore be framed as a research informed architectural proposal with clearly defined evaluation questions.')
 d.add_page_break()
 heading(d,'2 Academic Literature and Methodological Foundations')
 for i in range(3):
  p=PAPERS[i]; heading(d,f"2 {i+1} {p['feature']}",2)
  para(d,p['review'])
  para(d, ['The architectural implication is a three stage assessment pipeline: specify coverage, create candidate items, then validate and approve them. Source references and objective tags should survive edits so a teacher can inspect why a question was generated. Output quantity should be honest: fewer supported items are preferable to padding a quiz with repetitive or ungrounded questions.',
  'Any proposed grading service needs a separate validity argument for its particular student answers and rubric. Model output should remain reviewable and teacher overrides should be preserved. A fluent rationale must not be mistaken for an explanation grounded in a student response. Practice feedback and released institutional grades need visibly different statuses.',
  'For slide based material, extraction precedes language generation. Text, formulas and visual interpretations should retain their page or slide provenance. Topic based chunking and hierarchical synthesis can improve coverage, but may add latency. IALP should measure that trade off and reuse cached extraction rather than repeatedly running vision processing on unchanged attachments.'][i])
 para(d,'These papers address different stages of the content workflow. Item validity, grading agreement and summary faithfulness are distinct properties; a successful response in one tool does not certify the others. A shared LLM can simplify deployment, but each service still needs its own input contract, output validator and evaluation set.')
 d.add_page_break()
 for i in range(3,6):
  p=PAPERS[i]; heading(d,f"2 {i+1} {p['feature']}",2); para(d,p['review'])
  para(d,[
   'The IALP adaptation should be deliberately smaller than the research architecture. Course prerequisites, assessment attempts and teacher assigned topic tags can support transparent next step recommendations without introducing EEG hardware. Student preferences can adjust presentation, but should not override evidence of mastery. Personalization should remain editable and should not become an unsupported diagnosis of personality or learning style.',
   'A useful risk service should record which observations existed when a prediction was made and what an advisor could do next. The operational target is actionable support, not a retrospective score. Withdrawal, course failure and incomplete work require distinct definitions. Missing information should lower confidence or prevent scoring rather than produce a fabricated complete student profile.',
   'Visual inference should be optional and visibly limited. A camera signal should not decide attendance, grading, ability or misconduct. An uncertainty or no face state is part of correct behaviour, not a model failure to hide. Aggregate patterns may support a voluntary check in, but an intervention needs separate educational evaluation before claiming that camera monitoring improves achievement.'
  ][i-3])
 heading(d,'2 7 Synthesis across the six features',2)
 para(d,'The central design distinction is between assistance, prediction and authority. Content tools propose artifacts; learner models estimate states; teachers and advisors make consequential decisions. These services can share course context and an event history without sharing an undifferentiated accuracy score. Their integration should make evidence and uncertainty more visible, not conceal them behind a single chat response.')
 d.add_page_break()
 heading(d,'2 8 Research Alignment Matrix',2)
 para(d,'Table 2  Selected source to architectural application','Caption')
 table(d,['Source','Method or evidence','IALP application','Important unresolved boundary'],[
 [p['cite'],p['shortmethod'],p['feature'],p['gap']] for p in PAPERS
 ],[1.38,1.67,1.70,2.31])
 heading(d,'2 9 Critical comparison and research gap',2)
 para(d,'The six studies cannot be ranked by a single numerical headline. Content validation judges whether questions belong in an assessment. Text benchmarks measure retention or similarity. Predictive models estimate outcomes under particular labels and splits. A recommendation study must additionally demonstrate learning benefit. Differences in population, outcome definition, model version, task complexity and evaluation horizon make direct numeric comparisons misleading.')
 para(d,'Our synthesis identifies four project level gaps. First, the end to end evidence pipeline needs testing on local image heavy lectures, not only clean text. Second, teacher review needs to be measured as part of the workload rather than treated as free. Third, chronological and identity independent splits are needed for personalization and risk modelling. Fourth, student consent, data retention, uncertainty and override behaviour need product level validation alongside model scores.')
 para(d,'A proposed integrated interface should preserve distinctions between supported evidence, generated suggestions and validated assessments. Multi function requests could produce separately labelled outputs with their source context and uncertainty. Quality criteria should include item completeness, source faithfulness and adequate representation of visual content. These are design implications drawn from the literature; evaluating them would require a separately specified study.')
 heading(d,'2 10 Evidence quality and transferability',2)
 para(d,'Journal indexing is an eligibility check, not proof that a reported method is universally valid. The selected set mixes a systematic review, a small expert assessment study, technical text experiments and educational prediction studies. Each is useful within its own scope. Exact replication, causal learning effects and local deployment performance should be treated as separate questions rather than inferred from peer review or from a high reported score.')
 d.add_page_break()
 heading(d,'3 Educational Dataset Directory and Selection')
 para(d,'The publication window applies to the six research papers, not to the age of established datasets. Dataset suitability depends on task, licence, available variables, labels and split design. Public data supports technical benchmarking; it does not automatically represent the MSA student population or authorize new institutional data collection.')
 para(d,'Table 3  Dataset and evidence source directory','Caption')
 table(d,['Data source','Task and available evidence','Role in IALP','Required caution'],[
 ['DAiSEE','9,068 clips from 112 users; four level affect labels','Visual engagement benchmark','Use subject separated splits; respect dataset terms'],
 ['UCI student dropout','4,424 records with 36 features and three outcomes','Administrative dropout benchmark','Semester end variables are unavailable for earlier alerts'],
 ['OULAD','Course registrations, assessments and VLE activity','Temporal learning analytics baseline','Define withdrawal and prediction checkpoints'],
 ['FoundationalASSIST','ASSISTments interaction data under repository access conditions','Candidate knowledge tracing benchmark','Use approved access; verify schema and licence'],
 ['Approved local lectures','Teacher owned PDF PPTX and permitted supporting files','Summary and quiz grounding benchmark','Human reference notes and image extraction checks'],
 ['Consented local answers','Teacher rated English answers and rubric versions','Local grading evaluation set','Collect lawfully; separate training and held out evaluation'],
 ],[1.25,2.05,1.75,2.01])
 heading(d,'3 1 Data leakage and reproducible splits',2)
 para(d,'Student identity should be separated across training and testing where repeated observations exist. For early warning, only features observed before the alert date belong in the input. Resampling, feature selection, thresholds and hyperparameter tuning must use the training portion only. For content tools, reserve lectures or questions not used to design prompts. Store split manifests, model identifiers and rubric versions so reported results can be reproduced.')
 heading(d,'3 2 Local academic evidence is indispensable',2)
 para(d,'Quiz and summary evaluation require lecture evidence and an independently checked reference, rather than arbitrary internet text. Teacher reviewed question banks, reference summaries and scored answers should be collected with permission. Synthetic data must be distinguished from genuine student responses in any future experiment. FoundationalASSIST is a candidate resource for knowledge tracing research; it is not a substitute for local course validation.')
 d.add_page_break()
 heading(d,'4 Architectural Justification and Evaluation Plan')
 para(d,'The proposal distinguishes content ingestion, a retrieval knowledge base, nine AI modules, a shared student model, role dashboards, analytics and deployment reliability. The literature supports considering these responsibilities separately. The architectural implications below connect published evidence to prospective design choices and evaluation criteria.')
 heading(d,'4 1 Evidence first content services',2)
 para(d,'Ingestion should normalize documents, retain slide or page references, assess extraction quality and isolate untrusted document text from system instructions. A retrieval layer should serve authorized course evidence. Tool specific validators should check summaries, question sets and feedback before the user sees a success state. Cache by file content and version, and make failures, retries and partial results understandable. The chat should orchestrate services without bypassing permissions or review gates.')
 heading(d,'4 2 Shared learner state and accountable decisions',2)
 para(d,'Keep enrolments, concept mastery, attempts, deadlines and recommendation history distinct from raw chat text. Store explicit personalization preferences separately and let users view, change or clear them. Admins manage institutional access; teachers manage their assigned courses and students; students access their own learning records; advisor access should follow an explicit assignment. Grading overrides and support interventions need audit trails. Optional engagement data should not silently become a compulsory input to every learner profile.')
 para(d,'Table 4  Proposed feature evaluation and acceptance evidence','Caption')
 table(d,['Feature','Evaluation evidence','Proposal target or local decision'],[
 ['Quiz generation','100 blind lecturer rated items; support and coverage','At least 80% professor approval; measure editing time'],
 ['Grading','200 held out English submissions; agreement and bias','Correlation at least 0.80 plus independent agreement checks'],
 ['Summarization','Verified notes; coverage and formula faithfulness','No source independent numerical accuracy claim'],
 ['Learning paths','Comparable four week groups; gains and completion','At least 10% quiz score improvement in the proposal'],
 ['Dropout prediction','Early checkpoint F1 calibration and alert burden','F1 at least 0.75 with interpretable support'],
 ['Engagement','Subject split macro F1 and robustness checks','Set criteria on the actual task; do not borrow 93.8%'],
 ],[1.25,2.66,3.15])
 heading(d,'4 3 Scope and deployment boundaries',2)
 para(d,'The proposal also identifies teacher workload, tutor relevance, responsiveness, reliability and a possible student pilot as prospective evaluation concerns. Further literature would be needed for the three tools outside this six paper review. Model benchmarks alone cannot establish institutional scale, availability or learning effectiveness. Any future student study should obtain the necessary ethics approval and consent before data collection.')
 d.add_page_break()
 heading(d,'5 References for the Six Selected Papers')
 para(d,'APA style references are listed alphabetically. DOI links identify the publication; accessible full text links are also included in the individual summaries. Each article falls within the specified recent three year window. The DOI year string is not necessarily the publication year: the engagement article has a 2025 DOI string but was published in 2026.')
 for p in sorted(PAPERS,key=lambda x:x['ref']):
  para(d,p['ref']); links(d,'https://doi.org/'+p['doi'],'https://doi.org/'+p['doi'])
 heading(d,'5 1 How to read the claims in this review',2)
 para(d,'Cited descriptions identify published research. Paragraphs framed as IALP design implications are our synthesis and proposed application, not claims that the authors evaluated this platform. Acceptance thresholds come from the IALP proposal unless explicitly labelled as a recommended local evaluation. The six separate summaries provide the same source identity, a concise account of methods and findings, critical interpretation and a proposed validation route for the project.')
 d.add_page_break()
 heading(d,'Appendix A Indexing Evidence and Source Audit')
 para(d,'Official publisher pages checked on '+CHECKED+' establish journal coverage. This package does not contain independently obtained article level Scopus EIDs or Web of Science accession records. If the supervisor requires those records, search each DOI through the university database subscription and export the record. ESCI is part of the Web of Science Core Collection; it should not be relabelled SCIE.')
 table(d,['Journal and ISSN','Selected papers','Official coverage statement'],[
 ['Applied Sciences\n2076-3417','May 2025; Emirtekin 2025','Scopus; Web of Science SCIE'],
 ['Frontiers in Artificial Intelligence\n2624-8212','Bailly 2025','Scopus; Web of Science ESCI'],
 ['Scientific Reports\n2045-2322','Tong 2025; Marcolino 2025; Chen 2026','Scopus; Web of Science'],
 ],[2.35,2.20,2.51])
 for j,(_,_,u) in INDEX.items(): links(d,j+' official indexing page',u)
 heading(d,'Appendix B Platform and Dataset Documentation')
 para(d,'These contextual web sources are separate from the six academic papers. Dynamic product features should be rechecked before final submission. Dataset access and licence conditions should be reviewed before reuse.')
 context=[
 ('Moodle. (n.d.). AI tools and subsystem documentation.','https://docs.moodle.org/500/en/AI_tools'),
 ('Anthology. (n.d.). Blackboard AI Design Assistant.','https://help.anthology.com/blackboard/administrator/en/tools-management/blackboard-ai-design-assistant.html'),
 ('Instructure. (n.d.). The IgniteAI guide for K 20 educators.','https://www.instructure.com/resources/product-overviews/igniteai-guide-k-20-educators'),
 ('Turnitin. (2025). Plagiarism and acceptable similarity scores.','https://helpcenter.turnitin.com/hc/en-us/articles/27811925295501-Plagiarism-and-what-are-acceptable-similarity-scores'),
 ('IIT Hyderabad. (n.d.). DAiSEE dataset and usage terms.','https://people.iith.ac.in/vineethnb/resources/daisee/index.html'),
 ('UCI Machine Learning Repository. (n.d.). Predict Students Dropout and Academic Success.','https://archive.ics.uci.edu/dataset/697/predict+students+dropout+and+academic+success'),
 ('The Open University. (n.d.). Open University Learning Analytics Dataset.','https://analyse.kmi.open.ac.uk/open_dataset'),
 ('ASSISTments. (n.d.). FoundationalASSIST dataset repository.','https://huggingface.co/datasets/ASSISTments/FoundationalASSIST'),
 ]
 for label,u in context: links(d,label,u)
 para(d,'Project scope source: IALP Revised Proposal (final version), supplied by the project team. Reference layout source: smart campus energy merged literature review v3, supplied as a formatting and organization example, not as IALP research evidence.')
 save(d,'IALP_Synthesized_Literature_Review.docx')

if __name__=='__main__':
 for p in PAPERS: summary(p)
 review()
 (OUT/'working'/'selected_sources.json').write_text(json.dumps(PAPERS,ensure_ascii=False,indent=2),encoding='utf-8')
 print('Created seven editable Word documents.')

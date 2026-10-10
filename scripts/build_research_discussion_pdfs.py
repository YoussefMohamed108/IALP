"""Build two discussion PDFs from the verified six-paper reading shortlist."""
from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, KeepTogether
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from pypdf import PdfReader
import pypdfium2 as pdfium
from PIL import Image, ImageOps, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output' / 'pdf'
TMP = ROOT / 'tmp' / 'pdfs' / 'research_discussion'
OUT.mkdir(parents=True, exist_ok=True)
TMP.mkdir(parents=True, exist_ok=True)
pdfmetrics.registerFont(TTFont('Arial', 'C:/Windows/Fonts/arial.ttf'))
pdfmetrics.registerFont(TTFont('ArialBold', 'C:/Windows/Fonts/arialbd.ttf'))
pdfmetrics.registerFontFamily('Arial', normal='Arial', bold='ArialBold', italic='Arial', boldItalic='ArialBold')
NAVY = colors.HexColor('#142D46')
TEAL = colors.HexColor('#007F83')
styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='TitleIALP', fontName='ArialBold', fontSize=27, leading=32, textColor=NAVY, spaceAfter=18))
styles.add(ParagraphStyle(name='HeadingIALP', fontName='ArialBold', fontSize=17, leading=22, textColor=NAVY, spaceAfter=12))
styles.add(ParagraphStyle(name='SubIALP', fontName='ArialBold', fontSize=10.8, leading=15, textColor=TEAL, spaceBefore=9, spaceAfter=4))
styles.add(ParagraphStyle(name='BodyIALP', fontName='Arial', fontSize=10.2, leading=14.6, spaceAfter=7))
styles.add(ParagraphStyle(name='SmallIALP', fontName='Arial', fontSize=8.9, leading=12.5, spaceAfter=6))

PAPERS = [
dict(feature='Quiz generation', short='Generate, review, then evaluate', year='2025', venue='COLING, pp. 2246-2260',
 title='Automatic Multiple-Choice Question Generation and Evaluation Systems Based on LLM: A Study Case With University Resolutions',
 authors='Mucciaccia, S. S.; Meireles Paixao, T.; Wall Mutz, F.; Santos Badue, C.; Ferreira de Souza, A.; Oliveira-Santos, T.',
 url='https://aclanthology.org/2025.coling-main.154/', pdf='https://aclanthology.org/2025.coling-main.154.pdf', access='Open proceedings and full PDF',
 problem='Creating useful MCQs takes effort, and fluent generated questions can still contain ambiguous or incorrect answers.',
 method='An LLM pipeline creates and reviews MCQs from university regulations; a separate LLM evaluation system checks question integrity.',
 evidence='The paper compares automated judgments with human experts and studies the contribution of prompting and review components. No single numerical accuracy is claimed here.',
 fit='IALP can use lecture text as the source, validate answer options, and retain teacher approval. University regulations are a different domain from lectures.',
 simple='Think of three jobs: a writer drafts a question, an editor repairs it, and an examiner checks whether it is valid. A single model response is only a draft.',
 terms=[('MCQ', 'A question with several possible answers.'), ('Distractor', 'A wrong option that is plausible to a learner who misunderstands the topic.'), ('Grounding', 'Checking a generated claim against supplied source material.')],
 example='Illustrative example, not a paper result: a lecture states that overfitting means fitting training data too closely and generalizing poorly. Generate a question on that concept, then check that only one option is correct and every explanation agrees with the lecture.',
 question='Why not let the same model generate a question and immediately declare it correct?',
 answer='Its review can repeat the same misunderstanding. Independent checks against the source and teacher review provide stronger evidence than self-confidence.',
 limit='The study does not establish the quality of IALP\'s Qwen outputs. Repeated options, answer leakage, and unsupported claims need local checks.',
 pitch='This paper supports treating quiz generation as a checked workflow rather than accepting raw model output. We apply the idea to lecture documents and must test our questions with teachers.'),
dict(feature='Automated grading', short='Score individual rubric traits', year='2024', venue='EMNLP Findings, pp. 181-198',
 title='Unleashing Large Language Models\' Proficiency in Zero-shot Essay Scoring',
 authors='Lee, S.; Cai, Y.; Meng, D.; Wang, Z.; Wu, Y.', url='https://aclanthology.org/2024.findings-emnlp.10/', pdf='https://aclanthology.org/2024.findings-emnlp.10.pdf', access='Open proceedings and full PDF',
 problem='An overall grade alone hides which parts of a response are strong or weak.',
 method='Multi Trait Specialization scores separate writing traits through multiple prompting rounds and aggregates the trait scores.',
 evidence='On TOEFL11 and ASAP, the approach improves quadratic weighted kappa over straightforward prompting. Reported maximum QWK gains are 0.437 and 0.355, respectively; these are gains, not final scores or accuracy percentages.',
 fit='Supports criterion-level grading in IALP. Essay results do not establish performance for code, calculations, or all assignment types.',
 simple='Imagine a teacher grading content, organization, and language separately. The model receives explicit criteria for each, instead of guessing one overall grade.',
 terms=[('Zero-shot', 'Performing a task without worked examples in the prompt; this does not mean the model was never pretrained.'), ('Rubric', 'Rules describing what earns each score.'), ('QWK', 'Agreement with human scores, with larger score disagreements penalized more heavily.')],
 example='Illustrative example: an answer can explain a concept correctly but omit a required example. Give separate scores for correctness and completeness, then combine them using a published rubric. Our example is not the paper\'s exact scoring formula.',
 question='Why use agreement metrics instead of just accuracy?',
 answer='Grades are ordered. A prediction of 7 when a teacher gives 8 is a smaller error than predicting 2. QWK represents that distinction; teacher review also checks whether the explanation is valid.',
 limit='A persuasive rationale can still be wrong. Local calibration against teacher-scored work is required, especially after changing prompts or models.',
 pitch='The paper supports scoring specific criteria before producing an overall grade. IALP uses rubric-based feedback, but its Qwen grader still needs human agreement validation.'),
dict(feature='Lecture summarization', short='Preserve topics and verify facts', year='2025', venue='Expert Systems with Applications 269, 126371',
 title='Using LLM-supported lecture summarization system to improve knowledge recall and student satisfaction',
 authors='Xie, T.; Kuang, Y.; Tang, Y.; Liao, J.; Yang, Y.', url='https://doi.org/10.1016/j.eswa.2024.126371', pdf=None, access='Publisher abstract; full text may require library access',
 problem='A lecture can contain several themes that a short generic summary overlooks.',
 method='Combines graph-based theme segmentation with LLM generation and consistency evaluation.',
 evidence='An eight-week study involving 46 undergraduates reports improved knowledge recall and satisfaction. An effect size is not available in the material reviewed here.',
 fit='Supports topic-organized summaries of uploaded materials. IALP has not reproduced the study\'s theme-segmentation method or classroom intervention.',
 simple='Treat the lecture like a book with chapters. First identify the chapters, then summarize each, and finally check the claims against the original.',
 terms=[('Theme segmentation', 'Separating content into coherent topics.'), ('Consistency', 'Agreement between the summary and its source.'), ('Knowledge recall', 'What students can remember after learning.')],
 example='Illustrative example: lecture notes cover supervised learning, unsupervised learning, and overfitting. A useful summary retains all three with accurate distinctions, rather than devoting every sentence to the first topic.',
 question='How do we show a summary is educationally useful?',
 answer='Check factual accuracy and coverage with lecturers, then compare student recall with and without the summary. Shorter text alone is not evidence of better learning.',
 limit='The reviewed evidence comes from a small classroom study. It cannot guarantee benefits for every subject, institution, or model.',
 pitch='This paper connects summarization to learning outcomes. Our summaries should preserve important topics and facts, and we need a local study to establish their educational benefit.'),
dict(feature='Personalized learning paths', short='Update the route as mastery changes', year='2024', venue='Knowledge-Based Systems 303, 112431',
 title='Personalized process-type learning path recommendation based on process mining and deep knowledge tracing',
 authors='Zhang, F.; Feng, X.; Wang, Y.', url='https://doi.org/10.1016/j.knosys.2024.112431', pdf=None, access='Publisher abstract; full text may require library access',
 problem='A fixed learning sequence cannot respond well to changing knowledge or offer flexible routes.',
 method='Deep knowledge tracing estimates knowledge states; process mining constructs branching paths and a model recommends branches.',
 evidence='The publisher abstract reports better learning effectiveness and efficiency than comparison approaches. Exact datasets and numerical gains require full-text review.',
 fit='Supports mastery-informed recommendations. IALP currently uses deterministic/collaborative and Rasch logic, not this deep knowledge-tracing architecture.',
 simple='Think of navigation: the destination stays the same, but your route changes when a prerequisite is missing. A learning path chooses what to study next, not just what is popular.',
 terms=[('Knowledge tracing', 'Estimating how knowledge changes using a learner\'s interaction history.'), ('Process mining', 'Finding process patterns from recorded event sequences.'), ('Prerequisite', 'A concept needed before another concept can be learned effectively.')],
 example='Illustrative example: before gradient descent, a learner needs derivatives. Incorrect derivative answers trigger a review resource; later evidence of mastery permits moving forward. The example is not the paper\'s experiment.',
 question='Is predicting the next correct answer the same as improving learning?',
 answer='No. Prediction measures how well we estimate performance. A learning intervention must also demonstrate knowledge gain or reduced time to mastery.',
 limit='Historical paths can reflect course design and existing biases. A recommendation needs a learning goal and an evaluation of actual benefit.',
 pitch='The paper supports adapting a route to changing mastery. It motivates our recommender, but we should describe our simpler current method accurately and validate learning gains.'),
dict(feature='Dropout early warning', short='Predict early and explain the alert', year='2026', venue='Scientific Reports; DOI 10.1038/s41598-026-68508-4',
 title='Artificial intelligence-driven early warning for online learner dropout: temporal explainability and theory-grounded intervention',
 authors='Zhang, L.; Duan, S.', url='https://www.nature.com/articles/s41598-026-68508-4', pdf=None, access='Open publisher material; accepted version published 26 August 2026',
 problem='Late or unexplained risk predictions give advisors little opportunity to help.',
 method='Compares six algorithms using temporal OULAD features and SHAP explanations.',
 evidence='Uses 32,593 registrations. LightGBM reaches AUC 0.911 at day 120, while prospective analysis of still-enrolled learners gives 0.72-0.75. The difference matters for realistic early warning.',
 fit='Supports advisor alerts with explanations and time-aware validation. IALP uses XGBoost/UCI; its metrics cannot be compared directly with LightGBM/OULAD.',
 simple='A smoke alarm is useful before the fire spreads. Similarly, a risk model should warn while the student can still receive support, using only information available at that moment.',
 terms=[('Temporal feature', 'A variable capturing behavior over time.'), ('SHAP', 'A method attributing a model prediction to input features; attribution is not proof of causation.'), ('Prospective evaluation', 'Testing the prediction as it would be made before the outcome is known.')],
 example='Illustrative example: participation falls for two weeks and assignments are missed. The model flags risk, explains the strongest signals, and an advisor contacts the student. A low activity signal alone does not establish why the student is struggling.',
 question='Why might excellent retrospective performance disappoint in deployment?',
 answer='Late information can reveal the outcome, and new courses may differ from training data. Evaluate using time cutoffs and still-enrolled students to represent the intended decision.',
 limit='Explainability does not establish causal effects or prove that an intervention works. Alerts require advisor interpretation and outcome tracking.',
 pitch='The paper emphasizes useful timing and explanations. Our dropout feature must be evaluated before dropout occurs and should guide human support rather than label a student\'s fate.'),
dict(feature='Engagement recognition', short='Use behavior over time', year='2025', venue='Pattern Recognition 164, 111534',
 title='Behavior capture guided engagement recognition', authors='Bei, Y.; Guo, S.; Gao, K.; Feng, Z.',
 url='https://doi.org/10.1016/j.patcog.2025.111534', pdf=None, access='Publisher abstract; full text may require library access',
 problem='Background distractions and subtle movements make visual engagement hard to infer.',
 method='Behavior Capture-guided Transformer models eye, head, and trunk regions over time and detects disengagement behaviors.',
 evidence='The abstract reports DAiSEE accuracy of 64.51% and EmotiW-EP mean squared error of 0.0602. These measure different tasks and are not interchangeable.',
 fit='Direct DAiSEE connection. IALP currently uses YuNet and R3D-18, not BCTR; the handoff records 52.93% test accuracy. Protocols must match before judging the performance gap.',
 simple='One photograph cannot tell you whether someone is consistently paying attention. A sequence can reveal movement patterns, but visible behavior remains an imperfect proxy for learning.',
 terms=[('Spatiotemporal', 'Combining where a signal occurs with how it changes over time.'), ('Transformer attention', 'A learned mechanism for weighting information relationships.'), ('Macro-F1', 'An average of each class\'s F1 that gives minority classes equal importance.')],
 example='Illustrative example: repeated downward head movement across frames may be a useful feature, but the learner might be taking notes. The output should be a cautious estimate with consent, not a disciplinary conclusion.',
 question='Why report more than overall accuracy?',
 answer='A dominant class can make accuracy look acceptable while a rare class is never detected. Balanced accuracy, macro-F1, and per-class recall expose that problem.',
 limit='Camera position, lighting, individual behavior, and label quality affect estimates. Consent and no image retention are essential to our assistive workflow.',
 pitch='The paper suggests focusing on meaningful regions and temporal behavior. Our engagement model is different and still below its target; we must report that openly and use it only as an assistive signal.')
]

def p(text, kind='BodyIALP'):
    return Paragraph(escape(text), styles[kind])

def block(label, text):
    return [p(label, 'SubIALP'), p(text)]

def link(url, label):
    return Paragraph(f'<link href="{escape(url)}" color="#007F83">{escape(label)}</link>', styles['SmallIALP'])

def footer(c, doc):
    c.setStrokeColor(colors.HexColor('#D8E3E9'))
    c.line(45, 43, A4[0]-45, 43)
    c.setFont('Arial', 8)
    c.setFillColor(NAVY)
    c.drawString(45, 28, 'IALP | Research discussion | 27 September 2026')
    c.drawRightString(A4[0]-45, 28, str(doc.page))

def build(name, story):
    path = OUT/name
    doc = SimpleDocTemplate(str(path), pagesize=A4, rightMargin=46, leftMargin=46, topMargin=45, bottomMargin=58,
                           title=name.replace('_', ' ').replace('.pdf',''), author='IALP Project')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return path

def references():
    story = [p('References and reading access', 'HeadingIALP')]
    for i, x in enumerate(PAPERS, 1):
        story += [p(f'{i}. {x[authors_key]} ({x["year"]}). {x["title"]}. {x["venue"]}.', 'SmallIALP'), link(x['url'], 'Publisher / proceedings record'), p(x['access'], 'SmallIALP')]
        if x['pdf']:
            story += [link(x['pdf'], 'Open full-text PDF')]
        story += [Spacer(1, 5)]
    story += block('Evidence boundary', 'Three Elsevier papers were reviewed through publisher abstracts and metadata. Their detailed experimental protocols should be checked in the full text before making stronger claims. The dropout citation was listed as an accepted early version; recheck final bibliographic details before submission.')
    return story

authors_key='authors'
summary = [p('Six papers. Six core features.', 'TitleIALP'), p('Concise research summary for the supervisor discussion', 'HeadingIALP')]
summary += block('Selection', 'Quiz generation, automated grading, lecture summarization, personalized learning paths, dropout early warning, and engagement recognition.')
summary += block('Recency', 'All selections are from 2024-2026 and fall within 27 September 2023-27 September 2026. We interpret the requirement as published within the last three years.')
summary += block('Main project argument', 'The papers support a platform that helps teachers assess work, helps students study, adapts resources, and identifies students who may need support. They are related work; IALP combines different implementations and must validate them locally.')
summary += block('How to use this brief', 'Pages 2-4 contain two paper cards per page. Read the problem, method, evidence, and IALP connection. The separate study guide explains the concepts and includes rehearsal questions.')
summary += block('What to say accurately', 'We selected these papers to justify and evaluate our features. We did not reproduce every architecture, retrain Qwen, or achieve the papers\' reported scores.')
summary += [PageBreak()]
for i,x in enumerate(PAPERS):
    summary += [p(f'{i+1}. {x["feature"]} | {x["year"]}', 'HeadingIALP'), p(x['title'], 'SmallIALP')]
    for label,key in [('Problem','problem'),('Method','method'),('Evidence','evidence'),('Connection to IALP','fit')]:
        summary += block(label,x[key])
    summary += [link(x['url'], 'Read the source'), Spacer(1,12)]
    if i % 2 == 1:
        summary += [PageBreak()]
summary += references()
summary_path=build('IALP_Research_Papers_Summary.pdf', summary)

guide=[p('Understand the papers', 'TitleIALP'), p('A plain-language guide for tomorrow\'s discussion', 'HeadingIALP')]
guide += block('Your central explanation', 'IALP brings assessment, study support, personalization, and early warning into one academic workflow. Each paper provides evidence for one feature or suggests how it should be evaluated.')
guide += block('Five questions for every paper', 'What problem is being solved? What is the main idea? How was it tested? What do the results actually mean? How does it connect to our project?')
guide += block('Reading a research claim', 'A method is what the researchers built. A dataset is what they tested it on. A metric is how success was measured. A limitation tells you when the conclusion may fail. Keep all four connected when speaking.')
guide += block('Paper versus our project', 'The paper\'s result belongs to its model, data, and evaluation protocol. Our implementation needs its own evidence. Saying a feature is inspired by related work is different from saying we reproduced a study.')
guide += block('Preparation plan', 'Read the six explanation pages first. Next review the metric sheet. Finally answer the rehearsal questions aloud without reading, then check the suggested answers. Use the summary PDF as your discussion reference.')
guide += [PageBreak()]
for i,x in enumerate(PAPERS,1):
    guide += [p(f'{i}. {x["feature"]}', 'HeadingIALP'), p(x['short'], 'SubIALP')]
    guide += block('The idea in everyday language',x['simple'])
    guide += block('What the paper actually does',x['method'])
    guide += block('Terms you should understand', ' '.join(f'{term}: {meaning}' for term,meaning in x['terms']))
    guide += block('A worked example',x['example'])
    guide += block('What to be careful about',x['limit'])
    guide += block('Likely question',x['question'])
    guide += block('Suggested answer',x['answer'])
    guide += block('Your 30-second explanation',x['pitch'])
    guide += [link(x['url'], f'Source: {x["venue"]} ({x["year"]})'), PageBreak()]
guide += [p('Understand the evaluation metrics', 'HeadingIALP')]
for label,text in [
 ('Accuracy', 'The proportion of predictions that are correct. Example: 80 correct out of 100 is 80%. In imbalanced data, predicting the biggest class can produce misleadingly high accuracy.'),
 ('Precision and recall', 'Precision asks: of the students flagged, how many truly had the outcome? Recall asks: of all students with the outcome, how many were flagged? High recall can create more false alerts. Choose the tradeoff with the intended intervention in mind.'),
 ('F1 and macro-F1', 'F1 balances precision and recall. Macro-F1 calculates a score for each class and averages them equally. It is useful when rare engagement classes matter.'),
 ('Balanced accuracy', 'Average recall across classes. Example: perfect recall for one class and zero for another gives only 50% in a two-class problem, even if the first class dominates the dataset.'),
 ('ROC-AUC', 'How well a classifier ranks positive cases above negative cases across thresholds. An AUC of 0.91 is not 91% classification accuracy and does not specify a decision threshold.'),
 ('QWK and Pearson correlation', 'QWK measures agreement on ordered scores and penalizes larger disagreements. Pearson measures linear association. A grader can track score trends well but consistently grade too high, so correlation alone is insufficient.'),
 ('MSE', 'Mean squared error averages squared numeric prediction errors. Smaller is better on the same target scale; values from different scales or tasks cannot be compared directly.'),
 ('Data leakage', 'Using information that would not exist at prediction time. Predicting dropout using an outcome recorded after departure can make a model appear excellent while making it useless for early intervention.'),
 ('Educational benefit', 'Better predictions or fluent outputs do not automatically mean better learning. Measure recall, knowledge gain, time to mastery, and student/teacher feedback in a controlled pilot.')]:
    guide += block(label,text)
guide += [PageBreak(),p('Discussion rehearsal', 'HeadingIALP')]
for label,text in [
 ('Why these six features?', 'They cover assessment, studying, personalized resource selection, and student support. The list is our recommended shortlist; tutoring, originality, and adaptive difficulty remain additional project modules.'),
 ('What is your contribution if these ideas already exist?', 'Our contribution is the integration into one role-aware academic platform with lecture attachments, course authorization, teacher review, advisor workflows, and model-service boundaries. Do not claim a novel algorithm without demonstrating one.'),
 ('Did you train all the models?', 'No. Qwen and MiniLM are pretrained. The handoff records local training for dropout and originality and fine-tuning for engagement. Recommendation/difficulty logic is deterministic. Do not describe prompting as training.'),
 ('Why Qwen rather than the models in the papers?', 'It is our local generative backend. A different model choice can change quality and hardware requirements, so results from another model are motivation rather than proof of ours.'),
 ('What is still unfinished?', 'The handoff reports pending human evaluations and failed engagement/adaptive-difficulty gates. A working interface does not mean all models are validated for deployment.'),
 ('Can we compare our scores to theirs?', 'Only when tasks, data splits, preprocessing, labels, and metrics align. Different datasets or time windows make a direct comparison unreliable.'),
 ('What if asked about an unavailable detail?', 'Say: I verified the abstract and citation, but that detail needs full-text review. Explain what you do know and avoid guessing a sample size, architecture setting, or performance number.'),
 ('How should you close your explanation?', 'Describe the local test needed for each feature: teacher-approved questions, human-score agreement, factual summaries, learning gains, useful early alerts, and robust engagement evaluation.')]:
    guide += block(label,text)
guide += [PageBreak()] + references()
guide_path=build('IALP_Research_Papers_Study_Guide.pdf',guide)

for path in [summary_path,guide_path]:
    reader=PdfReader(str(path))
    text='\n'.join(page.extract_text() or '' for page in reader.pages)
    assert all(x['feature'] in text for x in PAPERS), 'Missing paper section'
    assert all((page.extract_text() or '').strip() for page in reader.pages), 'Empty page'
    doc=pdfium.PdfDocument(str(path))
    thumbs=[]
    for index in range(len(doc)):
        page=doc[index]
        bitmap=page.render(scale=1.3)
        im=bitmap.to_pil().convert('RGB')
        im.save(TMP/f'{path.stem}_{index+1:02}.png')
        im.thumbnail((298,422))
        tile=Image.new('RGB',(318,455),'#e5eaf0')
        tile.paste(im,((318-im.width)//2,8))
        ImageDraw.Draw(tile).text((10,435),f'Page {index+1}',fill='black')
        thumbs.append(tile)
        bitmap.close()
        page.close()
    cols=3
    sheet=Image.new('RGB',(cols*318,((len(thumbs)+cols-1)//cols)*455),'white')
    for i,im in enumerate(thumbs):
        sheet.paste(im,((i%cols)*318,(i//cols)*455))
    sheet.save(TMP/f'{path.stem}_contact.png')
    doc.close()
    print(f'{path}: {len(reader.pages)} pages; {path.stat().st_size} bytes; all six features present')

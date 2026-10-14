"""Export saved quizzes for genuine lecturer review; never fabricate ratings."""
import csv
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"data/evaluations/quiz-answer-first-context-20261014/qwen"


def main():
    markdown=["# IALP quiz review pack — 14 October 2026", "",
        "Generated practice questions for independent lecturer review. No human ratings have been entered.", "",
        "Check each item for source support, exactly one correct option, plausible distractors, clear wording, and appropriate difficulty. "
        "A quoted correct answer and an automated second pass do not establish educational validity.", "",
        "Some questions may quote slide fragments, have uneven choice lengths, or use acronyms without enough context. "
        "Flag these rather than counting them as successful solely because ten items were returned.", ""]
    rows=[]
    records=[json.loads(path.read_text(encoding="utf-8")) for path in sorted(SOURCE.glob("[0-9][0-9][0-9].json"))]
    for record in records:
        for question in record.get("result",{}).get("questions",[]):
            ident=f"{record['case']['id']:03}-{question['id']}"
            markdown += [f"## {ident} · {question['bloom']}","",question["prompt"],""]
            markdown += [f"- {chr(65+i)}. {option.replace(chr(10),' ')}" for i,option in enumerate(question["options"])]
            markdown += ["",f"**Marked answer:** {question['answer']}","",
                "**Source:** "+", ".join(question["source_refs"])+" · "+", ".join(question["source_sections"]),"",
                "> "+question["evidence_excerpt"].replace("\n","\n> "),"",
                "Reviewer: ______ · Supported: ___ · One correct option: ___ · Distractors: ___ · Clear: ___ · Bloom level: ___", "",
                "Comments: __________________________________________",""]
            rows.append({"id":ident,"prompt":question["prompt"],"marked_answer":question["answer"],"source":"; ".join(question["source_refs"]),
                         "supported":"","one_correct_option":"","plausible_distractors":"","clear_wording":"","appropriate_bloom":"","reviewer":"","comments":""})
    output=ROOT/"output"
    output.mkdir(exist_ok=True)
    md=output/"quiz-review-pack-20261014.md"
    md.write_text("\n".join(markdown),encoding="utf-8")
    with (output/"quiz-review-ratings-20261014.csv").open("w",newline="",encoding="utf-8-sig") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]) if rows else ["id"])
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"requests":len(records),"questions_for_review":len(rows),"review_pack":str(md),"human_ratings_completed":0}))


if __name__=="__main__":
    main()

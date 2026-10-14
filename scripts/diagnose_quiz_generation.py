"""Record the public fixture's raw quiz attempts for source/validator diagnosis."""
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_services.ollama_backend import OllamaBackend
from ai_services.gpu_backend import use_backend
from ai_services.model_tasks import generate_quiz
from ai_services.contracts import QuizRequest

MATERIAL = """[Slide 1] Supervised learning learns a mapping from labeled examples. Classification predicts a discrete class, while regression predicts a continuous value.
[Slide 2] Training data fits model parameters. Validation data selects hyperparameters. Test data estimates generalization and must not be used for model selection.
[Slide 3] Precision is true positives divided by predicted positives. Recall is true positives divided by actual positives. F1 is the harmonic mean of precision and recall.
[Slide 4] Overfitting occurs when a model fits training examples but generalizes poorly. Regularization and early stopping help limit overfitting.
[Slide 5] Gradient descent updates model parameters using gradients to reduce the loss. Backpropagation computes gradients by the chain rule."""


def main():
    calls=[]
    class ObservedBackend(OllamaBackend):
        def generate_json(self, **kwargs):
            result=super().generate_json(**kwargs)
            calls.append({"prompt":kwargs["user_prompt"], "response":copy.deepcopy(result)})
            return result
    with use_backend(ObservedBackend("qwen3.5:9b")):
        result=generate_quiz(QuizRequest(topic="Generate 10 MCQs on these machine learning concepts",question_count=10,
            question_types=["mcq"],documents=[{"name":"fixture","text":MATERIAL}]))
    output=ROOT/"data/evaluations/quiz-diagnostic-20261014.json"
    output.write_text(json.dumps({"calls":calls,"result":result.model_dump()},indent=2))
    print(json.dumps({"questions":len(result.questions),"calls":len(calls),"report":str(output)}))


if __name__=="__main__":
    main()

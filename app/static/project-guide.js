'use strict';
function recommend({ram, vram, disk, gpu, goal = 'balanced'}) {
  if (![ram,vram,disk].every(Number.isFinite) || ram < 4 || vram < 0 || disk < 1) throw new Error('Enter valid RAM, VRAM and free disk values.');
  const base = {model:null, title:'Use an API or upgrade the available headroom',
    detail:'For a comfortable local starting point, allow at least 12 GB system RAM and 20 GB free disk. Gemini is optional; it sends request content to Google and requires your own key and quota.'};
  if (ram < 12 || disk < 20) return base;
  if (gpu !== 'none' && vram >= 12 && ram >= 32 && disk >= 40 && goal === 'quality')
    return {model:'qwen3.5:9b',title:'More room for stronger study support',detail:'Start with the quantized 9B text-and-vision model and a modest context. It is likely slower than 4B; large lectures and images need extra memory.'};
  if (gpu !== 'none' && vram >= 6 && ram >= 16 && disk >= 30)
    return {model:'qwen3.5:4b',title:'A comfortable, balanced starting point',detail:'Start with 4B for text and vision. Leave GPU memory for lecture images and context. This is a conservative fit estimate; accuracy still needs checking on your lectures.'};
  return {model:'qwen3.5:2b',title:gpu === 'none' ? 'A small CPU-first trial' : 'Keep the model small',detail:'Try the 2B text-and-vision model with short inputs. CPU or partially offloaded inference can be slow, and small models are less reliable for difficult questions. Check Ollama hardware support before assuming GPU acceleration.'};
}
if (typeof module !== 'undefined') module.exports = {recommend};
if (typeof document !== 'undefined') {
  const form = document.querySelector('#hardwareForm');
  document.querySelector('#gpu').addEventListener('change', event => {
    if (event.target.value === 'none') document.querySelector('#vram').value = '0';
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    const error = document.querySelector('#hardwareError');
    error.textContent = '';
    try {
      const data = new FormData(form);
      const result = recommend({ram:Number(data.get('ram')),vram:Number(data.get('vram')),disk:Number(data.get('disk')),gpu:data.get('gpu'),goal:data.get('goal')});
      const panel = document.querySelector('#hardwareResult');
      panel.replaceChildren();
      for (const [tag,text] of [['span','Your starting point'],['h3',result.model || result.title],['p',result.detail],...(result.model ? [['code',`ollama pull ${result.model}`]] : []),['p','Estimates, not measured speed or accuracy. Verify image support in the installed model list. Higher context and multiple models increase memory use.']]) {
        const node = document.createElement(tag); node.textContent = text;
        if (tag === 'span') node.className = 'eyebrow';
        panel.append(node);
      }
    } catch (failure) { error.textContent = failure.message; }
  });
}

/* Plain-text export of validated results; includes answers hidden in disclosure panels. */
function formatChatOutput(message) {
  const stringify = value => typeof value === 'string' ? value : Array.isArray(value)
    ? value.map(stringify).join(', ') : value == null ? '' : typeof value === 'object'
    ? Object.entries(value).map(([key, item]) => `${key}: ${stringify(item)}`).join('; ') : String(value);
  function resultText(tool, result) {
    const lines = [];
    const r = result || {};
    if (r.notice) lines.push(`Note: ${r.notice}`);
    if (r.summary) lines.push(r.summary);
    if (r.answer) lines.push(r.answer);
    if (r.key_points?.length) lines.push('Key points', ...r.key_points.map(point => `- ${stringify(point)}`));
    if (r.questions?.length) {
      lines.push('Practice questions');
      r.questions.forEach((q, index) => {
        lines.push(`${index + 1}. ${q.prompt || q.question || ''}`);
        (q.options || []).forEach((option, pos) => lines.push(`${String.fromCharCode(65 + pos)}. ${stringify(option)}`));
        lines.push(`Answer: ${stringify(q.answer)}`, `Rationale: ${q.rationale || ''}`);
        if (q.source_refs?.length) lines.push(`Sources: ${q.source_refs.join(', ')}`);
        if (q.source_sections?.length) lines.push(`Sections: ${q.source_sections.join(', ')}`);
        if (q.evidence_excerpt) lines.push(`Lecture evidence: ${q.evidence_excerpt}`);
        lines.push('');
      });
    }
    if (r.study_cards?.length) {
      lines.push('Study cards');
      r.study_cards.forEach(card => lines.push(`Q: ${card.front || card.question || ''}`, `A: ${card.back || card.answer || ''}`,
        ...(card.source_ref ? [`Source: ${card.source_ref}${card.source_section ? ` · ${card.source_section}` : ''}`] : [])));
    }
    for (const key of ['hints', 'follow_up_questions', 'sources', 'key_point_sources', 'limitations']) {
      if (r[key]?.length) lines.push(key.replaceAll('_', ' '), ...r[key].map(stringify));
    }
    for (const item of r.visual_documents || []) {
      if (item.visual_detail) lines.push(`${item.name}: ${item.visual_detail}`);
    }
    return lines.join('\n');
  }
  if (!message.result) return message.content || '';
  if (Array.isArray(message.result.outputs)) {
    return [...message.result.outputs.map(item => `${item.tool.replaceAll('-', ' ')}\n\n${resultText(item.tool, item.result)}`),
      ...(message.result.errors || []).map(item => `${item.tool}: ${item.message}`),
      ...(message.result.visual_documents || []).filter(item => item.visual_detail).map(item => `${item.name}: ${item.visual_detail}`)].join('\n\n');
  }
  return resultText(message.tool, message.result) || message.content || '';
}

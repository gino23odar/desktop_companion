const $ = id => document.getElementById(id);

export function configurePersonal(mutate, getTargets) {
  const syncNote = () => {
    const enabled = $('kind').value === 'mood' && Number($('duration').value) > 0;
    $('note-field').hidden = !enabled;
    $('note').disabled = !enabled;
    $('send-now').hidden = !$('duration').value;
  };
  $('duration').onchange = syncNote;
  $('kind').onchange = syncNote;
  syncNote();
  $('send-now').onclick = () => {
    if (!$('target').reportValidity() || !$('note').reportValidity()) return;
    mutate('POST', '/temporary', appearance(), 'Temporary surprise published.');
  };
  $('finish').onclick = () => mutate('DELETE', '/temporary', undefined, 'Previous design restored.');
  $('disable-game').onclick = () => mutate('DELETE', '/challenge', undefined, 'Tap challenge disabled.');
  $('game').onsubmit = event => {
    event.preventDefault();
    const choices = Array.from($('rewards').querySelectorAll(':checked'), input => {
      const [kind, target_id] = input.value.split(':');
      return {kind, target_id};
    });
    if (choices.length < 1 || choices.length > 8) {
      $('game-help').textContent = 'Choose between one and eight rewards.';
      return;
    }
    mutate('PUT', '/challenge', {choices, taps: Number($('taps').value),
      duration: Number($('reward-time').value)}, 'Tap challenge enabled.');
  };
  let previous;
  function render(data, reload) {
    const rule = data.challenge;
    $('expires').textContent = data.expires_at
      ? 'Returns to the previous design at ' + new Date(data.expires_at).toLocaleString()
      : 'No temporary design is active.';
    $('finish').hidden = !data.expires_at;
    $('disable-game').hidden = !rule;
    $('game-help').textContent = rule ? 'Active · ' + data.progress + ' / ' + rule.taps + ' taps' : 'Off';
    const key = JSON.stringify(rule);
    if (!reload && key === previous) return;
    previous = key;
    $('taps').value = rule?.taps ?? 3;
    $('reward-time').value = rule?.duration ?? 60;
    $('rewards').replaceChildren();
    for (const [kind, ids] of Object.entries(getTargets())) {
      for (const id of ids) {
        const label = document.createElement('label');
        label.className = 'check';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.value = kind + ':' + id;
        input.checked = !!rule?.choices.some(c => c.kind === kind && c.target_id === id);
        label.append(input, id + ' · ' + kind);
        $('rewards').append(label);
      }
    }
  }
  return render;
}

export function appearance() {
  const body = {kind: $('kind').value, target_id: $('target').value};
  if ($('duration').value) body.duration = Number($('duration').value);
  if (!$('note').disabled && $('note').value.trim()) body.note = $('note').value.trim();
  return body;
}

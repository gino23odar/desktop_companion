// Only the one-time invitation crosses the clipboard. The admin token stays in StudioApi.
export function installPairing($, api, perform, status) {
  const field = $('pair-code');
  let timer;
  function clear() {
    clearInterval(timer);
    field.value = '';
    $('pair-current').hidden = true;
    $('pair-time').textContent = '';
  }

  $('pair-create').onclick = () => perform(async () => {
    const {hostname, protocol, origin} = location;
    if (protocol !== 'https:' && !['127.0.0.1', '[::1]'].includes(hostname)) {
      throw Error('Open Studio over HTTPS, or use 127.0.0.1 for local tests.');
    }
    const invite = await api().request('POST', '/pairing');
    clear();
    if (!/^[A-Za-z0-9_-]{32}$/.test(invite.code) || invite.expires_in !== 300) {
      throw Error('Unexpected setup code. Check your server version.');
    }
    field.value = `SVINKA1 ${origin} ${invite.code}`;
    $('pair-current').hidden = false;
    const end = Date.now() + 1000 * invite.expires_in;
    function countdown() {
      const seconds = Math.ceil((end - Date.now()) / 1000);
      if (seconds <= 0) {
        clear();
        status('Setup code expired.');
      } else {
        $('pair-time').textContent = `Expires in ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')} or on first use.`;
      }
    }
    timer = setInterval(countdown, 1000);
    countdown();
    status(protocol === 'http:' || ['127.0.0.1', '[::1]', 'localhost'].includes(hostname)
      ? 'This local code works on this computer only.'
      : 'Send this code privately to the person pairing Svinka.');
  });

  $('pair-copy').onclick = async () => {
    if (!field.value) return;
    try {
      await navigator.clipboard.writeText(field.value);
      if (field.value) status('Code copied. Paste it in Companion under Pair a PC.');
    } catch {
      field.select();
      status('Copy the selected code manually.');
    }
  };

  $('pair-cancel').onclick = () => perform(async () => {
    await api().request('DELETE', '/pairing');
    clear();
    status('Any unused code has been cancelled. Paired devices stay connected.');
  });
  window.addEventListener('pagehide', clear);
  return clear;
}

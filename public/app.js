const start = document.querySelector('#start');
const notice = document.querySelector('#notice');
const badge = document.querySelector('#badge');
document.querySelector('#year').textContent = new Date().getFullYear();
let activeExpiry = null;
function showError(message) { notice.textContent = message; notice.classList.add('error'); }
async function refresh() {
  try {
    const response = await fetch('/api/status');
    if (!response.ok) throw new Error('Connection failed. Refresh to try again.');
    const state = await response.json();
    notice.classList.remove('error');
    if (state.key) {
      activeExpiry = state.expiresAt;
      badge.textContent = 'Key active'; badge.classList.add('ready');
      document.querySelector('#key-area').hidden = false;
      document.querySelector('#key').value = state.key;
      document.querySelector('#expiry').textContent = 'Expires ' + new Date(state.expiresAt * 1000).toLocaleString();
      document.querySelector('#step-two').textContent = '✓';
      start.hidden = true;
      notice.textContent = 'You’re all set. Copy your key into Zinc Hub.';
    } else {
      badge.textContent = state.configured ? 'Ready' : 'Setup in progress';
      badge.classList.toggle('ready', state.configured);
      start.disabled = !state.configured;
      start.innerHTML = (state.pending ? 'Restart checkpoint' : 'Get access key') + ' <span aria-hidden="true">↗</span>';
      notice.textContent = state.configured ? 'You’ll return here after completing Linkvertise.' : 'The owner is connecting Linkvertise. Keys will be available soon.';
      if (new URLSearchParams(location.search).has('error')) showError('Checkpoint could not be verified. Start again from this page in the same browser.');
    }
    history.replaceState(null, '', '/');
  } catch (error) { badge.textContent = 'Offline'; showError(error.message); }
}
start.addEventListener('click', async () => {
  start.disabled = true;
  notice.textContent = 'Opening your checkpoint…';
  try {
    const response = await fetch('/api/start', {method: 'POST'});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Unable to start checkpoint.');
    location.assign(data.url);
  } catch (error) { showError(error.message); start.disabled = false; }
});
document.querySelector('#copy').addEventListener('click', async () => {
  const input = document.querySelector('#key');
  try { await navigator.clipboard.writeText(input.value); document.querySelector('#copy').textContent = 'Copied!'; }
  catch { input.select(); showError('Select and copy the key manually.'); }
});
setInterval(() => { if (activeExpiry && Date.now() >= activeExpiry * 1000) location.reload(); }, 30000);
refresh();

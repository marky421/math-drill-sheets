const $ = id => document.getElementById(id);
let current = null;
let page = 'worksheet';
const params = new URLSearchParams(location.search);
function status(message) { $('status').textContent = message || ''; }
function settings() { return {operation:$('operation').value,digits:Number($('digits').value),count:Number($('count').value),work:$('work').value,example:$('example').checked}; }
function updateWork() {
  const one = $('digits').value === '1';
  const op = $('operation').value;
  const subtract = one && op === 'subtraction';
  const mixed = one && op === 'mixed';
  $('work').querySelector('[value=some]').disabled = subtract;
  $('work').querySelector('[value=every]').disabled = subtract || mixed;
  if ((subtract && $('work').value !== 'none') || (mixed && $('work').value === 'every')) $('work').value = subtract ? 'none' : 'some';
  const warning = $('work-warning');
  warning.hidden = !subtract;
  warning.textContent = subtract ? 'One-digit subtraction cannot borrow, so only None is available.' : '';
  const mixedNote = $('mixed-note');
  mixedNote.hidden = !mixed;
  mixedNote.textContent = mixed ? 'One-digit mixed keeps both operations: Some makes all addition problems carry. Subtraction cannot borrow, so Every problem is unavailable.' : '';
  $('work').title = mixed ? 'One-digit mixed can use Some: all addition problems carry, while subtraction cannot borrow. Every problem is unavailable.' : '';
}
function showPage(which) {
  if (!current) return;
  page = which;
  $('worksheet-tab').setAttribute('aria-selected', which === 'worksheet');
  $('key-tab').setAttribute('aria-selected', which === 'key');
  const path = `/api/sheets/${current.code}/${which}.pdf`;
  $('preview').src = `${path}#toolbar=0&view=FitH&zoom=${$('zoom').value}`;
}
function display(data) {
  current = data; status('');
  $('sheet-code').textContent = data.code;
  $('code-input').value = data.code;
  $('worksheet-link').href = `/api/sheets/${data.code}/worksheet.pdf`;
  $('key-link').href = `/api/sheets/${data.code}/key.pdf`;
  $('download-worksheet-link').href = `/api/sheets/${data.code}/worksheet.pdf?download=1`;
  $('download-key-link').href = `/api/sheets/${data.code}/key.pdf?download=1`;
  $('result').hidden = false;
  history.replaceState(null,'',`?code=${data.code}`);
  showPage('worksheet');
  $('result').scrollIntoView({behavior:'smooth',block:'start'});
}
async function generate() {
  status('Generating…');
  try {
    const response = await fetch('/api/sheets',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(settings())});
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Could not generate a sheet.');
    display(data);
  } catch (error) { status(error.message); }
}
async function openCode(code) {
  status('Opening…');
  try {
    const response = await fetch(`/api/sheets/${encodeURIComponent(code)}`);
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Code not found.');
    const s = data.settings;
    $('operation').value=s.operation; $('digits').value=s.digits; $('count').value=s.count;
    updateWork(); $('work').value=s.work; $('example').checked=s.example;
    display(data);
  } catch(error) { status(error.message); }
}
for (const id of ['operation','digits']) $(id).addEventListener('change',updateWork);
$('make-form').addEventListener('submit',e=>{e.preventDefault();generate();});
$('open-form').addEventListener('submit',e=>{e.preventDefault();openCode($('code-input').value.trim().toUpperCase());});
$('fresh').addEventListener('click',generate);
$('worksheet-tab').addEventListener('click',()=>showPage('worksheet'));
$('key-tab').addEventListener('click',()=>showPage('key'));
$('zoom').addEventListener('input',()=>{$('zoom-value').textContent=`${$('zoom').value}%`;showPage(page);});
updateWork();
if (params.has('code')) openCode(params.get('code').trim().toUpperCase());

const $ = id => document.getElementById(id);
const makeForm = $('make-form');
const fields = makeForm.elements;
const count = $('count');
let current = null;
let page = 'worksheet';
const params = new URLSearchParams(location.search);
function status(message) { $('status').textContent = message || ''; }

function settings() {
  return {
    operation: fields.operation.value,
    digits: Number(fields.digits.value),
    count: count.valueAsNumber,
    work: fields.work.value,
    example: $('example').checked,
  };
}

function updateWork() {
  const one = fields.digits.value === '1';
  const op = fields.operation.value;
  const subtract = one && op === 'subtraction';
  const mixed = one && op === 'mixed';
  $('work-some').disabled = subtract;
  $('work-every').disabled = subtract || mixed;
  if (subtract) fields.work.value = 'none';
  if (mixed && fields.work.value === 'every') fields.work.value = 'some';
  $('work-warning').hidden = !subtract;
  $('mixed-note').hidden = !mixed;
}

function updateCount() {
  const min = Number(count.min);
  const max = Number(count.max);
  $('count-value').textContent = count.value;
  count.setAttribute('aria-valuetext', `${count.value} problems`);
  count.style.setProperty('--fill', (count.valueAsNumber - min) / (max - min));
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
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  $('result').scrollIntoView({behavior: reduceMotion ? 'auto' : 'smooth', block: 'start'});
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
    fields.operation.value = s.operation;
    fields.digits.value = String(s.digits);
    fields.work.value = s.work;
    count.value = s.count;
    $('example').checked = s.example;
    updateWork();
    updateCount();
    display(data);
  } catch(error) { status(error.message); }
}
for (const radio of [...fields.operation, ...fields.digits]) {
  radio.addEventListener('change', updateWork);
}
count.addEventListener('input', updateCount);
makeForm.addEventListener('submit',e=>{e.preventDefault();generate();});
$('open-form').addEventListener('submit',e=>{e.preventDefault();openCode($('code-input').value.trim().toUpperCase());});
$('fresh').addEventListener('click',generate);
$('worksheet-tab').addEventListener('click',()=>showPage('worksheet'));
$('key-tab').addEventListener('click',()=>showPage('key'));
$('zoom').addEventListener('input',()=>{$('zoom-value').textContent=`${$('zoom').value}%`;showPage(page);});
updateWork();
updateCount();
if (params.has('code')) openCode(params.get('code').trim().toUpperCase());

'use strict';
const field = id => document.getElementById(id);
let plan = null;
const display = value => { field('output').textContent = JSON.stringify(value, null, 2); };

async function request(path, body) {
  const response = await fetch(path, {
    method: body ? 'POST' : 'GET', body, credentials: 'same-origin', cache: 'no-store'
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function reset() {
  plan = null;
  field('save').disabled = true;
}

field('file').addEventListener('change', reset);
field('preview').addEventListener('click', async () => {
  reset();
  const file = field('file').files[0];
  const kind = file?.name.split('.').pop()?.toLowerCase();
  if (!file || !['xlsx', 'json'].includes(kind)) {
    display('Select a synthetic Excel or JSON file.');
    return;
  }
  try {
    const result = await request('/api/preview/' + kind, file);
    if (field('file').files[0] !== file) return;
    display(result.rows);
    if (result.rows.length) {
      plan = result.plan;
      field('save').disabled = false;
    }
  } catch (error) { display(error.message); }
});
field('save').addEventListener('click', async event => {
  if (!event.isTrusted || !plan) return;
  const approved = plan;
  reset();
  try {
    await request('/api/save', JSON.stringify({plan: approved}));
    display(await request('/api/readback'));
  } catch (error) { display(error.message); }
});
field('readback').addEventListener('click', async () => {
  try { display(await request('/api/readback')); }
  catch (error) { display(error.message); }
});

function addCondition() {
const container = document.getElementById('conditionsList');
const row = document.createElement('div');
row.className = 'condition-row';

const fieldSelect = document.createElement('select');
fields.forEach(f => {
const opt = document.createElement('option');
opt.value = f;
opt.textContent = f;
fieldSelect.appendChild(opt);
});

const includeCheckbox = document.createElement('input');
includeCheckbox.type = 'checkbox';
includeCheckbox.checked = true;
includeCheckbox.id = `include_${Date.now()}`;

const includeLabel = document.createElement('label');
includeLabel.htmlFor = includeCheckbox.id;
includeLabel.className = 'checkbox-label';
includeLabel.innerHTML = '<span>包含</span>';
includeCheckbox.addEventListener('change', (e) => {
row.classList.toggle('excluded', !e.target.checked);
includeLabel.querySelector('span').textContent = e.target.checked ? '包含' : '排除';
});

const regexInput = document.createElement('input');
regexInput.type = 'text';
regexInput.className = 'regex-input';
regexInput.placeholder = '输入正则表达式...';

const deleteBtn = document.createElement('button');
deleteBtn.className = 'btn-danger';
deleteBtn.textContent = '删除';
deleteBtn.onclick = () => row.remove();

row.appendChild(fieldSelect);
row.appendChild(includeCheckbox);
row.appendChild(includeLabel);
row.appendChild(regexInput);
row.appendChild(deleteBtn);

container.appendChild(row);
}

// 清空所有

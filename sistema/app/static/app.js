// Máscaras, confirmações, prévia e câmera para fotos, consulta de CPF na nossa base.
(function () {
  const so = s => (s || '').replace(/\D/g, '');
  const mascaras = {
    cpf: v => { v = so(v).slice(0, 11); return v.replace(/(\d{3})(\d)/, '$1.$2').replace(/(\d{3})(\d)/, '$1.$2').replace(/(\d{3})(\d{1,2})$/, '$1-$2'); },
    cnpj: v => { v = so(v).slice(0, 14); return v.replace(/^(\d{2})(\d)/, '$1.$2').replace(/^(\d{2})\.(\d{3})(\d)/, '$1.$2.$3').replace(/\.(\d{3})(\d)/, '.$1/$2').replace(/(\d{4})(\d)/, '$1-$2'); },
    telefone: v => { v = so(v).slice(0, 11); return v.length > 10 ? v.replace(/(\d{2})(\d{5})(\d{0,4})/, '($1) $2-$3') : v.replace(/(\d{2})(\d{4})(\d{0,4})/, '($1) $2-$3').replace(/[-\s(]+$/, ''); },
  };
  document.querySelectorAll('[data-mascara]').forEach(el => {
    const f = mascaras[el.dataset.mascara];
    if (el.value) el.value = f(el.value);
    el.addEventListener('input', () => { el.value = f(el.value); });
  });

  document.querySelectorAll('form[data-confirmar]').forEach(f => f.addEventListener('submit', ev => {
    if (!confirm(f.dataset.confirmar)) ev.preventDefault();
  }));
  document.querySelectorAll('[data-enviar]').forEach(el => el.addEventListener('change', () => el.form.submit()));

  // Tipo de pessoa: mostra campos de empresa/crachá só para funcionário e prestador
  const tipo = document.querySelector('#form-pessoa #tipo');
  function atualizarTipo() {
    const t = tipo ? tipo.value : '';
    document.querySelectorAll('[data-so-para]').forEach(el => { el.hidden = !el.dataset.soPara.split(' ').includes(t); });
    const val = document.getElementById('valido_ate');
    if (val) val.required = t === 'visitante';
  }
  if (tipo) { tipo.addEventListener('change', atualizarTipo); atualizarTipo(); }

  // Equipamento: sugere a porta padrão do tipo
  const tipoEq = document.querySelector('#form-equipamento #tipo');
  if (tipoEq) tipoEq.addEventListener('change', () => {
    const porta = document.getElementById('porta');
    const padrao = JSON.parse(tipoEq.dataset.portas || '{}')[tipoEq.value];
    if (porta && !porta.value && padrao) porta.value = padrao;
  });

  // Prévia da foto escolhida
  function mostrar(previaId, arquivo) {
    const p = document.getElementById(previaId);
    p.innerHTML = '';
    p.style.backgroundImage = `url('${URL.createObjectURL(arquivo)}')`;
  }
  document.querySelectorAll('input[type=file][data-previa]').forEach(inp => inp.addEventListener('change', () => {
    if (inp.files[0]) mostrar(inp.dataset.previa, inp.files[0]);
  }));

  // Câmera do computador (webcam da portaria)
  document.querySelectorAll('[data-camera]').forEach(btn => btn.addEventListener('click', async () => {
    const previa = document.getElementById(btn.dataset.camera);
    const input = document.querySelector(`input[data-previa="${btn.dataset.camera}"]`);
    if (btn.dataset.ligada) {
      const video = previa.querySelector('video');
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth; canvas.height = video.videoHeight;
      canvas.getContext('2d').drawImage(video, 0, 0);
      video.srcObject.getTracks().forEach(t => t.stop());
      canvas.toBlob(blob => {
        const arq = new File([blob], 'camera.jpg', { type: 'image/jpeg' });
        const dt = new DataTransfer(); dt.items.add(arq); input.files = dt.files;
        mostrar(btn.dataset.camera, arq);
      }, 'image/jpeg', 0.9);
      delete btn.dataset.ligada; btn.textContent = 'Usar a câmera';
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' } });
      previa.style.backgroundImage = ''; previa.innerHTML = '';
      const video = document.createElement('video');
      video.autoplay = true; video.playsInline = true; video.srcObject = stream;
      previa.appendChild(video);
      btn.dataset.ligada = '1'; btn.textContent = 'Tirar a foto';
    } catch (e) {
      alert('Não foi possível abrir a câmera. Confira a permissão do navegador ou escolha um arquivo.');
    }
  }));

  // CPF: valida e procura na nossa própria base
  const form = document.getElementById('form-pessoa');
  const cpf = document.getElementById('cpf');
  const dica = document.getElementById('cpf-dica');
  async function consultarCPF() {
    const n = so(cpf.value);
    if (n.length !== 11) return;
    const r = await fetch(`/api/cpf/${n}?condominio=${form.dataset.condominio}`).then(x => x.json()).catch(() => null);
    if (!r) return;
    dica.className = 'dica';
    if (!r.valido) { dica.className = 'dica erro'; dica.textContent = 'CPF inválido. Confira os números.'; return; }
    const editando = form.querySelector('input[name=id]');
    if (r.ja_cadastrado && !editando) {
      dica.className = 'dica erro';
      dica.textContent = 'Este CPF já está cadastrado aqui: ';
      const a = document.createElement('a'); a.href = `/pessoas/${Number(r.ja_cadastrado.id)}`; a.textContent = r.ja_cadastrado.nome;
      dica.append(a, '.');
      return;
    }
    if (r.encontrado) {
      for (const k of ['nome', 'telefone', 'email', 'nascimento']) {
        const el = document.getElementById(k);
        if (el && !el.value && r.encontrado[k]) { el.value = k === 'telefone' ? mascaras.telefone(r.encontrado[k]) : r.encontrado[k]; }
      }
      dica.className = 'dica ok'; dica.textContent = 'Pessoa já cadastrada em outro condomínio: dados preenchidos. Confira antes de salvar.';
      return;
    }
    dica.className = 'dica ok'; dica.textContent = 'CPF válido.';
  }
  if (cpf && form) { cpf.addEventListener('blur', consultarCPF); cpf.addEventListener('input', () => { if (so(cpf.value).length === 11) consultarCPF(); }); }
})();
